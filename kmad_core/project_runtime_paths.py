"""Native shared runtime and one-time, private-channel relocation.

Production roots come from Windows, never from client environment or argv.
Explicit probes/roots are constructor dependencies for isolated tests only.
"""
import ctypes
from ctypes import wintypes as w
import hashlib
import json
import os
from pathlib import Path
import uuid
from contextlib import contextmanager

from . import draft_store as ds
from .project_document import locked, safe_path, file_guard, publish


def normalized(path):
    return os.path.normcase(os.path.abspath(str(path).removeprefix('\\\\?\\')))


def final_handle(handle):
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.GetFinalPathNameByHandleW.argtypes = [w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD]
    b = ctypes.create_unicode_buffer(32768)
    n = k.GetFinalPathNameByHandleW(handle, b, len(b), 0)
    ds.need(0 < n < len(b), 'SETUP_REQUIRED')
    return Path(b.value.removeprefix('\\\\?\\'))


def final_path(path):
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    k.CreateFileW.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    h = k.CreateFileW(str(path), 0, 7, None, 3, 0x02000000, None)
    ds.need(h != ctypes.c_void_p(-1).value, 'SETUP_REQUIRED')
    try: return final_handle(h)
    finally: k.CloseHandle(h)


def known_folder(folder_id):
    class GUID(ctypes.Structure):
        _fields_ = [('bytes', ctypes.c_ubyte * 16)]
    g = GUID((ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(folder_id).bytes_le))
    shell = ctypes.WinDLL('shell32'); ole = ctypes.WinDLL('ole32')
    shell.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), w.DWORD, w.HANDLE, ctypes.POINTER(w.LPWSTR)]
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    result = w.LPWSTR()
    ds.need(shell.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(result)) == 0, 'SETUP_REQUIRED')
    try: return Path(result.value)
    finally: ole.CoTaskMemFree(result)


def native_profile():
    # FOLDERID_Profile uses OS identity, independent of USERPROFILE.
    return known_folder('5e6c858f-0e22-4760-9afe-ea3317b67173')


def package_status():
    k = ctypes.WinDLL('kernel32'); n = w.UINT(0)
    k.GetCurrentPackageFullName.argtypes = [ctypes.POINTER(w.UINT), w.LPWSTR]
    return k.GetCurrentPackageFullName(ctypes.byref(n), None)


# The private source-export builder sets this in the copied public tree only.
PUBLIC_PREVIEW_SOURCE = True


class RuntimePaths:
    def __init__(self, home, *, resolve=final_path, package=package_status, env_home=None, handle=final_handle):
        self.home = Path(home); self.root = self.home / '.kmad-core' / 'runtime'
        self.session = self.root / 'project-session.json'
        self.resolve = resolve; self.package = package; self.handle = handle
        self.env_home = env_home
        self.binding = self.install = self.user_data = self.host_session_id = None
        self.preview = None

    @classmethod
    def production(cls, *, prepare_preview=False):
        value = cls(native_profile(), env_home=os.environ.get('USERPROFILE'))
        value.check_home()
        value.configure(Path(__file__).resolve().parent.parent, prepare_preview=prepare_preview)
        return value

    def configure(self, install, *, prepare_preview=False):
        from .project_instance import discover, layout, present, read
        from .project_preview import MARKER, SOURCE_MARKER, PreviewInstallation
        ds.need(self.install is None, 'SETUP_REQUIRED')
        self.install = Path(install)
        marker = self.install / MARKER
        source_marker = self.install / SOURCE_MARKER
        if present(marker):
            self.preview = PreviewInstallation(self, read(self, marker))
        elif PUBLIC_PREVIEW_SOURCE or present(source_marker):
            ds.need(PUBLIC_PREVIEW_SOURCE and present(source_marker), 'SETUP_REQUIRED')
            self.preview = PreviewInstallation(self, read(self, source_marker), source=True)
        if self.preview:
            self.preview.configure(self, prepare=prepare_preview)
            return
        ds.need(not prepare_preview, 'SETUP_REQUIRED')
        self.binding = discover(self, self.install)
        if self.binding:
            ds.need(self.package() == 15700, 'UNSUPPORTED_LAUNCH_CONTEXT')
            self.root, self.user_data = layout(self.home, self.binding)
            self.session = self.root / 'project-session.json'

    def check_home(self):
        ds.need(self.env_home is None or normalized(self.env_home) == normalized(self.home), 'SETUP_REQUIRED')
        self.check_path(self.home)

    def check_path(self, path, stream=None):
        path = Path(path)
        if stream is None:
            probe = path
            while not probe.exists():
                ds.need(probe.parent != probe, 'SETUP_REQUIRED'); probe = probe.parent
            actual = self.resolve(probe)
        else:
            import msvcrt
            probe = path; actual = self.handle(msvcrt.get_osfhandle(stream.fileno()))
        name = normalized(actual)
        ds.need('\\packages\\' not in name or '\\localcache\\' not in name, 'UNSUPPORTED_LAUNCH_CONTEXT')
        ds.need(name == normalized(probe), 'SETUP_REQUIRED')
        # Existing safe-root/file checks reject reparse points in ancestors.
        ds.safe_root(probe if probe.is_dir() else probe.parent)

    def bind_bridge(self, path):
        """Do not let a live stdio bridge silently follow a host restart."""
        self.validate(path)
        if self.binding:
            from .project_instance import read
            from .project_session import validate_session
            control = self.control_path()
            guard = safe_path(control).open('rb')
            try:
                self.check_path(control, guard)
                self.validate(path)
                state = read(self, self.session)
                validate_session(state)
                self.host_session_id = state['sessionId']
            except Exception:
                guard.close()
                raise
            self._bridge_guard = guard

    def control_path(self):
        if self.preview:
            return self.preview.identity_path
        from .project_instance import base, BINDING
        return base(self.home) / self.binding['slot'] / BINDING

    def native_context(self, legacy):
        ds.need(self.package() == 15700, 'UNSUPPORTED_LAUNCH_CONTEXT')
        self.check_home(); self.check_path(legacy)
        for part in ('project-session.json', 'auth', 'auth/current.json'):
            self.check_path(Path(legacy) / part)

    def validate_installation(self, session):
        self.check_home()
        if self.install:
            from .project_instance import discover, read
            if self.preview:
                record = read(self, self.control_path())
                self.preview.check_identity(self, record)
                ds.need(record['installationId'] == self.binding['installationId'], 'SETUP_REQUIRED')
            else:
                ds.need(discover(self, self.install) == self.binding, 'SETUP_REQUIRED')
            guard = getattr(self, '_bridge_guard', None)
            if guard is not None:
                self.check_path(self.control_path(), guard)
        ds.need(normalized(session) == normalized(self.session), 'SETUP_REQUIRED')
        for part in ('', 'auth', 'auth/current.json', 'auth/auth.lock', 'project-session.json', 'project-session.lock'):
            self.check_path(self.root / part)

    def validate(self, session):
        self.validate_installation(session)
        if self.host_session_id:
            from .project_instance import read
            ds.need(read(self, self.session)['sessionId'] == self.host_session_id, 'ROUTE_STALE')

    @contextmanager
    def guard(self, *roots):
        roots = (self.preview.base if self.preview else self.root, *map(Path, roots))
        def check(path, stream=None):
            if any(normalized(path) == normalized(r) or normalized(path).startswith(normalized(r) + os.sep) for r in roots):
                self.check_path(path, stream)
        with file_guard(check): yield


class RuntimeMove:
    def __init__(self, paths, legacy, *, owner_pid=None):
        ds.need(not getattr(paths, 'binding', None), 'SETUP_REQUIRED')
        self.paths = paths; self.legacy = Path(legacy)
        self.owner_pid = owner_pid
        self.pending = None

    def inventory(self):
        from .project_participants import validate
        self.paths.native_context(self.legacy)
        files = {}; auth = self.legacy / 'auth'
        if auth.exists():
            for p in sorted(auth.rglob('*')):
                self.paths.check_path(p)
                ds.safe_root(p if p.is_dir() else p.parent)
                if p.is_dir(): continue
                safe_path(p)
                if p.name.endswith('.lock'): continue
                files[p.relative_to(self.legacy).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
        registry = auth / 'current.json'
        data = json.loads(registry.read_bytes()) if registry.exists() else None
        if data is not None:
            validate(data)
            from .project_participants import Registry, _crypt
            reg = Registry(self.legacy / 'project-session.json')
            for participant_id, entry in data['participants'].items():
                generation = reg.generation(entry['selector'], entry['credentialRevision'], entry.get('generationOperationId'))
                self.paths.check_path(generation)
                ds.need(generation.is_file(), 'CREDENTIAL_UNAVAILABLE')
                payload = ds.decode(_crypt(generation.read_bytes(), True))
                ds.need(payload.get('installationId') == data['installationId'] and
                        payload.get('participantId') == participant_id and
                        payload.get('credentialRevision') == entry['credentialRevision'], 'CREDENTIAL_MISMATCH')
                try: secret = bytes.fromhex(payload['secret'])
                except (ValueError,KeyError,TypeError): raise ds.DraftError('CREDENTIAL_MISMATCH') from None
                ds.need(hashlib.sha256(secret).hexdigest() == entry['verifier'], 'CREDENTIAL_MISMATCH')
        session = self.legacy / 'project-session.json'
        raw = session.read_bytes() if session.exists() else None
        previous = json.loads(raw) if raw else {}
        if raw and self.owner_pid is not None:
            from .project_session import validate_session, process_start
            validate_session(previous)
            try: live = process_start(previous['ownerPid']) == previous['ownerStartTime']
            except ds.DraftError: live = False
            ds.need(not live or previous['ownerPid'] == self.owner_pid, 'PROJECT_WINDOW_IN_USE')
        return dict(source=str(self.legacy), files=files, installationId=data['installationId'] if data else None,
                    participantCount=len(data['participants']) if data else 0,
                    sessionDigest=hashlib.sha256(raw).hexdigest() if raw else None,
                    reopenPath=previous.get('documentPath'))

    def preview(self):
        self.paths.native_context(self.legacy)
        if self.paths.root.exists():
            self.paths.validate(self.paths.session)
            receipt = self.paths.root / 'relocation.json'
            if receipt.exists():
                self.paths.check_path(receipt)
                saved = json.loads(receipt.read_bytes())
                complete = self.paths.root / 'relocation-complete.json'
                if complete.exists():
                    self.paths.check_path(complete)
                    ds.need(json.loads(complete.read_bytes()) == saved, 'RELOCATION_CONFLICT')
                    return dict(required=False, destination=str(self.paths.root))
                marker = self.legacy / 'runtime-retired.json'
                if not marker.exists():
                    current = self.inventory()
                    ds.need(saved['sourceSnapshot'] == current, 'RELOCATION_CONFLICT')
                    self.pending = current
                    return dict(required=True, recovering=True, destination=str(self.paths.root), **current)
                self.paths.check_path(marker)
                ds.need(json.loads(marker.read_bytes()) == saved, 'RELOCATION_CONFLICT')
                current = self.inventory()
                ds.need(current == saved['sourceSnapshot'], 'RELOCATION_CONFLICT')
                self.pending = current
                return dict(required=True, recovering=True, destination=str(self.paths.root), **current)
            else:
                current = self.inventory()
                ds.need(not current['files'] and not current['sessionDigest'], 'RELOCATION_CONFLICT')
            return dict(required=False, destination=str(self.paths.root))
        self.pending = self.inventory()
        # Even a legacy session without participants must not be silently discarded.
        return dict(required=bool(self.pending['files'] or self.pending['sessionDigest']),
                    destination=str(self.paths.root), **self.pending)

    def commit(self):
        ds.need(self.pending is not None, 'RELOCATION_PREVIEW_REQUIRED')
        self.paths.native_context(self.legacy)
        (self.legacy/'auth').mkdir(parents=True, exist_ok=True)
        with self.paths.guard(self.legacy), locked(self.legacy/'auth/auth.lock'), locked(self.legacy/'project-session.lock'):
            ds.need(self.inventory() == self.pending, 'STALE')
            receipt = dict(schemaVersion=1, sourceSnapshot=self.pending, destination=str(self.paths.root))
            # Probe the actual newly-created old-side marker handle BEFORE target publication.
            # Retain the probe on failure as evidence; never interpret it as retirement.
            probe = self.legacy / ('runtime-retired.' + str(uuid.uuid4()) + '.pending')
            with probe.open('xb') as f:
                self.paths.check_path(probe, f)
                f.write(json.dumps(receipt, sort_keys=True).encode()); f.flush(); os.fsync(f.fileno())
            self.paths.root.parent.mkdir(parents=True, exist_ok=True)
            self.paths.check_path(self.paths.root.parent)
            if not self.paths.root.exists():
                stage = self.paths.root.with_name('runtime.' + str(uuid.uuid4()) + '.staging')
                stage.mkdir(); self.paths.check_path(stage)
                for rel, digest in self.pending['files'].items():
                    source = self.legacy / rel; dest = stage / rel
                    raw = source.read_bytes(); ds.need(hashlib.sha256(raw).hexdigest() == digest, 'STALE')
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with dest.open('xb') as f:
                        self.paths.check_path(dest, f); f.write(raw); f.flush(); os.fsync(f.fileno())
                    ds.need(hashlib.sha256(dest.read_bytes()).hexdigest() == digest, 'COMMIT_UNKNOWN')
                with (stage/'relocation.json').open('xb') as f:
                    self.paths.check_path(stage/'relocation.json', f)
                    f.write(json.dumps(receipt, sort_keys=True).encode()); f.flush(); os.fsync(f.fileno())
                ds.need(self.inventory() == self.pending, 'STALE')
                os.rename(stage, self.paths.root)  # Windows no-overwrite publication.
            self.paths.check_path(self.paths.root/'relocation.json')
            ds.need(json.loads((self.paths.root/'relocation.json').read_bytes()) == receipt, 'RELOCATION_CONFLICT')
            for rel, digest in self.pending['files'].items():
                dest = self.paths.root/rel; self.paths.check_path(dest)
                ds.need(hashlib.sha256(dest.read_bytes()).hexdigest() == digest, 'COMMIT_UNKNOWN')
            ds.need(self.inventory() == self.pending, 'STALE')
            marker = self.legacy/'runtime-retired.json'
            if not marker.exists(): os.rename(probe, marker)
            self.paths.check_path(marker)
            ds.need(json.loads(marker.read_bytes()) == receipt, 'COMMIT_UNKNOWN')
            # Durable destination completion severs the dependency on legacy
            # session/auth bytes. An incomplete publication still requires the
            # exact source snapshot above; completed operation never reimports it.
            complete = self.paths.root/'relocation-complete.json'
            publish(complete, receipt, None,
                    lambda value: ds.need(value == receipt, 'RELOCATION_CONFLICT'))
            ds.need(json.loads(complete.read_bytes()) == receipt, 'COMMIT_UNKNOWN')
        return self.pending.get('reopenPath')

    def create_empty(self):
        ds.need(self.pending is not None and not self.pending['files'] and not self.pending['sessionDigest'], 'RELOCATION_PREVIEW_REQUIRED')
        self.paths.native_context(self.legacy)
        self.paths.root.mkdir(parents=True, exist_ok=False)
        self.paths.validate(self.paths.session)
