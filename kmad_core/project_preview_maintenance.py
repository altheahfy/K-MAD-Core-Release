"""Private NSIS helper. No Project host, credential access or recursive removal."""

from contextlib import ExitStack, contextmanager
import ctypes
from ctypes import wintypes as w
from hashlib import file_digest
import json
import msvcrt
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import sys
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4
import winreg

from . import draft_store as ds, preview_install_windows as windows, project_instance as instance
from .project_preview import LAUNCHER, PreviewInstallation
from .project_runtime_paths import RuntimePaths, final_path, known_folder, native_profile, normalized


GUID = 'd7d13ae0-f0fd-5a38-8bcb-474d57f6a79b'
PRODUCT = 'K-MAD-Core-Preview'
INSTALL_KEY = rf'Software\{GUID}'
REMOVE_KEY = rf'Software\Microsoft\Windows\CurrentVersion\Uninstall\{GUID}'
UNINSTALLER = f'Uninstall {PRODUCT}.exe'
ICON = 'uninstallerIcon.ico'
RELEASE = 'resources/core/preview-release.json'
VIEW = winreg.KEY_WOW64_64KEY
REPARSE = stat.FILE_ATTRIBUTE_REPARSE_POINT


class Stop(Exception):
    pass


def require(condition, code, path=None):
    if not condition:
        raise Stop(code, str(path) if path is not None else '')


def item(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    require(not info.st_file_attributes & REPARSE, 'REPARSE', path)
    require(stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1), 'UNSAFE_FILE', path)
    return info


def walk_error(error):
    raise error


def inspect_tree(root):
    for parent, dirs, files in os.walk(root, topdown=True, followlinks=False, onerror=walk_error):
        for name in (*dirs, *files):
            path = Path(parent) / name
            require(not name.casefold().endswith(('.kmad', '.kmad.data')), 'PROJECT', path)
            require(item(path) is not None, 'CHANGED', path)


def ancestors(path):
    current = path
    for parent in reversed(path.parents):
        info = item(parent)
        if info is None:
            return current
        require(stat.S_ISDIR(info.st_mode), 'BAD_DIRECTORY', parent)
        current = parent
    return current


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def registry(root, key, view=VIEW):
    try:
        with winreg.OpenKey(root, key, access=winreg.KEY_READ | view) as handle:
            return {name: value for name, value, kind in (
                winreg.EnumValue(handle, index) for index in range(winreg.QueryInfoKey(handle)[1]))
                if kind == winreg.REG_SZ}
    except FileNotFoundError:
        return None


def register(key, **values):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE | VIEW) as handle:
        for name, value in values.items():
            winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, value)


def remove_registration(key):
    try:
        winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, key, VIEW)
    except FileNotFoundError:
        pass


def remove_value(key, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, access=winreg.KEY_SET_VALUE | VIEW) as handle:
            winreg.DeleteValue(handle, name)
    except FileNotFoundError:
        pass


@contextmanager
def shell_link():
    def guid(value):
        return (ctypes.c_ubyte * 16).from_buffer_copy(UUID(value).bytes_le)

    def method(interface, index, result, *types):
        vtable = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *types)(vtable[index])

    ole = ctypes.OleDLL('ole32')
    ole.CoInitializeEx(None, 2)
    link, file = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole.CoCreateInstance(guid('00021401-0000-0000-c000-000000000046'), None, 1,
                             guid('000214f9-0000-0000-c000-000000000046'), ctypes.byref(link))
        query = method(link, 0, ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
        query(link, guid('0000010b-0000-0000-c000-000000000046'), ctypes.byref(file))

        def read(path):
            method(file, 5, ctypes.HRESULT, w.LPCWSTR, w.DWORD)(file, str(path), 0)
            out = ctypes.create_unicode_buffer(32768)
            method(link, 3, ctypes.HRESULT, w.LPWSTR, ctypes.c_int, ctypes.c_void_p, w.DWORD)(
                link, out, len(out), None, 4)
            return out.value

        def write(path, target):
            method(link, 20, ctypes.HRESULT, w.LPCWSTR)(link, str(target))
            method(link, 9, ctypes.HRESULT, w.LPCWSTR)(link, str(target.parent))
            method(file, 6, ctypes.HRESULT, w.LPCWSTR, w.BOOL)(file, str(path), True)

        yield read, write
    finally:
        for interface in (file, link):
            if interface:
                method(interface, 2, w.ULONG)(interface)
        ole.CoUninitialize()


def shortcuts(target, operation):
    launcher = target / LAUNCHER
    for folder_id in ('a77f5d77-2e2b-44c3-a6a2-aba601054a51', 'b4bfcc3a-db2c-424c-b029-7fe99a87c641'):
        folder = known_folder(folder_id)
        # A redirected Desktop is optional. The current user's Programs link is required.
        if folder_id.startswith('b4bf') and (not folder.drive or str(folder).startswith('\\\\')):
            continue
        link = folder / f'{PRODUCT}.lnk'
        ancestors(link)
        require(normalized(final_path(folder)) == normalized(folder), 'BAD_DIRECTORY', folder)
        with shell_link() as (read, write):
            if item(link) is not None:
                matches = normalized(read(link)) == normalized(launcher)
                if operation == 'uninstall' and matches:
                    link.unlink()
                if operation != 'uninstall':
                    require(matches, 'FILE_CONFLICT', link)
            elif operation == 'install':
                write(link, launcher)


def ordinary(path):
    raw = str(path)
    path = Path(raw)
    require(raw == str(path) and re.match(r'^[a-zA-Z]:\\', raw), 'BAD_DIRECTORY', raw)
    require(path != Path(path.anchor), 'DRIVE_ROOT', path)
    require(all(not re.search(r'[<>:"|?*\x00-\x1f]|[ .]$', name) and name not in ('.', '..') and
                not name.casefold().endswith(('.kmad', '.kmad.data')) and not os.path.isreserved(name)
                for name in path.parts[1:]), 'BAD_DIRECTORY', path)
    return path


def require_fixed_drive(path):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetDriveTypeW.argtypes = (w.LPCWSTR,)
    require(kernel.GetDriveTypeW(path.anchor) == 3, 'MISSING_DRIVE', path)
    filesystem = ctypes.create_unicode_buffer(32)
    volume = windows.api(kernel, 'GetVolumeInformationW', w.BOOL, w.LPCWSTR, w.LPWSTR, w.DWORD,
                         ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD), w.LPWSTR, w.DWORD)
    require(volume(path.anchor, None, 0, None, None, None, filesystem, len(filesystem)), 'MISSING_DRIVE', path)
    require(filesystem.value.casefold() == 'ntfs', 'BAD_DIRECTORY', path)


def require_access(path, access, failure):
    try:
        with windows.open_path(path, access):
            pass
    except PermissionError:
        raise Stop(failure, str(path)) from None


def file_identity(info):
    return [info.volume, info.index_high, info.index_low]


def direct_protection(handle, path, user):
    owner, entries, _ = windows.access_list(handle, path)
    return windows.safe_access(owner, entries, windows.trusted_principals(user, path))


@contextmanager
def pinned_parents(path):
    with ExitStack() as stack:
        for parent in reversed(path.parents):
            _, info = stack.enter_context(windows.open_path(parent, share=windows.READ_SHARE | windows.WRITE_SHARE))
            require(info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY, 'BAD_DIRECTORY', parent)
        yield


def anchor_id(path):
    require_fixed_drive(path)
    anchor = ancestors(path)
    require(anchor != path and normalized(final_path(anchor)) == normalized(anchor), 'BAD_DIRECTORY', path)
    info = anchor.stat()
    require(info.st_dev and info.st_ino, 'MISSING_DRIVE', path)
    return [str(anchor), info.st_dev, info.st_ino]


def read_json(path):
    if item(path) is None:
        return None
    require(normalized(final_path(path)) == normalized(path), 'BAD_DIRECTORY', path)
    return ds.decode(path.read_bytes())


@contextmanager
def single_maintenance():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, w.BOOL, w.LPCWSTR)
    kernel.CreateMutexW.restype = w.HANDLE
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    handle = kernel.CreateMutexW(None, False, rf'Global\KMadPreviewMaintenance-{GUID}')
    previous = ctypes.get_last_error()
    require(bool(handle), 'BUSY')
    try:
        require(previous != 183, 'BUSY')
        yield
    finally:
        kernel.CloseHandle(handle)


def require_stopped(root):
    class Entry(ctypes.Structure):
        _fields_ = [('size', w.DWORD), ('usage', w.DWORD), ('pid', w.DWORD), ('heap', ctypes.c_size_t),
                    ('module', w.DWORD), ('threads', w.DWORD), ('parent', w.DWORD), ('priority', w.LONG),
                    ('flags', w.DWORD), ('name', w.WCHAR * 260)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = (w.DWORD, w.DWORD)
    kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = (w.HANDLE, ctypes.POINTER(Entry))
    kernel.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
    kernel.OpenProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    kernel.QueryFullProcessImageNameW.argtypes = (w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
    times = windows.api(kernel, 'GetProcessTimes', w.BOOL, w.HANDLE, *(ctypes.POINTER(w.FILETIME),) * 4)

    def process_info(pid):
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            require(ctypes.get_last_error() == 87, 'PROCESS_UNKNOWN', root)
            return None
        try:
            name = ctypes.create_unicode_buffer(32768)
            size = w.DWORD(len(name))
            require(kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)), 'PROCESS_UNKNOWN', root)
            created, exited, kernel_time, user_time = (w.FILETIME() for _ in range(4))
            stamp = ((created.dwHighDateTime << 32) | created.dwLowDateTime
                     if times(handle, *(ctypes.byref(t) for t in (created, exited, kernel_time, user_time))) else 0)
            return normalized(name.value), stamp
        finally:
            kernel.CloseHandle(handle)

    def origin(image, stamp, parent_pid):
        if image == normalized(root / LAUNCHER):
            return 'CORE'
        if not parent_pid or not stamp:
            return 'ORIGIN_UNKNOWN'
        try:
            parent = process_info(parent_pid)
        except Stop:
            return 'ORIGIN_UNKNOWN'
        if not parent or not 0 < parent[1] < stamp:
            return 'ORIGIN_UNKNOWN'
        path = Path(parent[0])
        if path == Path(normalized(root / LAUNCHER)):
            return 'CORE'
        protected = registry(winreg.HKEY_LOCAL_MACHINE, r'Software\Microsoft\Windows\CurrentVersion') or {}
        program_files = protected.get('ProgramFilesDir')
        if not isinstance(program_files, str) or not path.is_relative_to(Path(normalized(program_files)) / 'windowsapps'):
            return 'ORIGIN_UNKNOWN'
        if (path.name == 'codex.exe' and
                any(part.startswith('openai.codex_') for part in path.parts)):
            return 'BRIDGE_CODEX'
        if (path.name == 'chatgpt.exe' and
                any(part.startswith('openai.chatgpt') for part in path.parts)):
            return 'BRIDGE_CHATGPT'
        return 'ORIGIN_UNKNOWN'

    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    require(snapshot not in (None, ctypes.c_void_p(-1).value), 'PROCESS_UNKNOWN', root)
    try:
        entry = Entry()
        entry.size = ctypes.sizeof(entry)
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        require(bool(more), 'PROCESS_UNKNOWN', root)
        running = set()
        while more:
            if entry.name.casefold() in (LAUNCHER.casefold(), 'python.exe', 'pythonw.exe'):
                proc = process_info(entry.pid)
                if proc and proc[0].startswith(normalized(root) + '\\'):
                    running.add(origin(*proc, entry.parent))
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        require(ctypes.get_last_error() == 18, 'PROCESS_UNKNOWN', root)
        if running:
            raise Stop('RUNNING', str(root), ','.join(sorted(running)))
    finally:
        kernel.CloseHandle(snapshot)


def inventory(data):
    require(isinstance(data, dict), 'BAD_INVENTORY')
    names = {}
    for name, checksum in data.items():
        relative = PureWindowsPath(name)
        require(not relative.drive and not relative.root and relative.as_posix() == name and
                all(part not in ('..', '.') and not os.path.isreserved(part) for part in relative.parts) and
                re.fullmatch(r'[0-9a-f]{64}', checksum) and name.casefold() not in names, 'BAD_INVENTORY')
        names[name.casefold()] = (name, checksum)
    return names


class Maintenance:
    def __init__(self, private):
        data = json.loads((private / 'inventory.json').read_text(encoding='utf-8'))
        self.current = inventory(data['current'])
        self.legacy = inventory(data['legacy'])
        self.previous_release = inventory(data.get('previous', {}))
        self.trial4_release = inventory(data.get('trial4', {}))
        self.trial5_release = inventory(data.get('trial5', {}))
        self.trial6_release = inventory(data.get('trial6', {}))
        self.trial8_release = inventory(data.get('trial8', {}))
        self.trial9_release = inventory(data.get('trial9', {}))
        self.previous_inventories = (
            self.legacy, self.previous_release, self.trial4_release,
            self.trial5_release, self.trial6_release, self.trial8_release, self.trial9_release,
        )
        self.version = data['version']
        self.user = windows.token_user()
        self.limits = {}
        self.created = []
        self.checked_directories = set()
        self.private = private
        self.base = native_profile() / '.kmad-core-preview'
        self.stamp = self.base / 'maintenance.json'
        ancestors(self.base)
        item(self.base)
        identity = read_json(self.base / 'identity.json')
        self.previous = None
        if identity is not None:
            resource = ordinary(identity['installRoot'])
            paths = RuntimePaths(self.base.parent)
            paths.install = resource
            PreviewInstallation(paths, {}).check_identity(paths, identity)
            self.previous = resource.parent.parent

        for view in (winreg.KEY_WOW64_32KEY, VIEW):
            require(all(registry(winreg.HKEY_LOCAL_MACHINE, key, view) is None for key in (INSTALL_KEY, REMOVE_KEY)),
                    'MACHINE_INSTALL')
        raw = registry(winreg.HKEY_CURRENT_USER, INSTALL_KEY)
        remove = registry(winreg.HKEY_CURRENT_USER, REMOVE_KEY)
        require(raw is not None or remove is None, 'REGISTRATION_MISMATCH')
        self.registration = raw or {}
        if raw is not None:
            require('InstallLocation' in raw and raw.get('AppId', 'com.kmad.core.preview') == 'com.kmad.core.preview',
                    'REGISTRATION_MISMATCH')
            registered = ordinary(raw['InstallLocation'])
            if self.previous is not None:
                require(normalized(registered) == normalized(self.previous), 'REGISTRATION_MISMATCH', self.previous)
            self.previous = registered
        self.previous_stamp = read_json(self.stamp)
        if self.previous is None and self.previous_stamp is not None:
            self.previous = ordinary(self.previous_stamp['installRoot'])
        if self.previous is not None:
            self.verify_anchor(self.previous)
            if self.previous_stamp is None:
                # r2 predates the stored volume check. Prove the existing install by immutable payload bytes.
                release = self.previous / RELEASE
                originals = [assets[RELEASE.casefold()][1] for assets in self.previous_inventories
                             if RELEASE.casefold() in assets]
                require(raw is not None and item(release) is not None and digest(release) in originals,
                        'UNVERIFIED_PREVIOUS', self.previous)

    def verify_anchor(self, target):
        current = anchor_id(target)
        if self.previous_stamp is not None:
            given = self.previous_stamp
            require(given.get('schemaVersion') == 1 and normalized(given['installRoot']) == normalized(target),
                    'REGISTRATION_MISMATCH', target)
            saved = Path(given['anchor'][0])
            require(saved in target.parents and item(saved) is not None and
                    normalized(final_path(saved)) == normalized(saved), 'MISSING_DRIVE', target)
            info = saved.stat()
            require([info.st_dev, info.st_ino] == given['anchor'][1:], 'MISSING_DRIVE', target)
            if given.get('rootIdentity') is not None and item(target) is not None:
                with windows.open_path(target) as (_, info):
                    require(file_identity(info) == given['rootIdentity'], 'CHANGED', target)
        return current

    def target(self, value):
        target = ordinary(value)
        if self.previous is not None:
            require(normalized(target) == normalized(self.previous), 'SAME_LOCATION_ONLY', self.previous)
        roots = [self.base, self.base.parent / '.kmad-core']
        for slot in instance.SLOTS:
            marker = instance.base(self.base.parent) / slot / instance.BINDING
            ancestors(marker)
            binding = read_json(marker)
            if binding is not None:
                instance.validate_binding(binding)
                require(binding['slot'] == slot, 'PROTECTED_DIRECTORY', target)
                roots.extend(instance.recorded(binding[key]) for key in ('installRoot', 'projectParent'))
        for root in roots:
            require(not (target.is_relative_to(root) or root.is_relative_to(target)), 'PROTECTED_DIRECTORY', target)
        self.verify_anchor(target)
        info = item(target)
        if info is not None:
            require(stat.S_ISDIR(info.st_mode) and normalized(final_path(target)) == normalized(target), 'BAD_DIRECTORY', target)
        return target

    def select(self, target):
        self.preflight(target)
        self.check_install_location(target)
        if item(target) is not None and self.previous is None:
            self.check_empty_folder_access(target)

    @staticmethod
    def check_empty_folder_access(target):
        require_access(target, windows.ADD_FILE, 'CANNOT_CREATE_FILE')
        require_access(target, windows.ADD_DIRECTORY, 'CANNOT_CREATE_DIRECTORY')

    def alternative(self, requested):
        if self.previous is not None or not re.match(r'^[A-Za-z]:\\', requested):
            return ''
        candidate = Path(Path(requested).anchor) / PRODUCT
        if normalized(candidate) == normalized(requested):
            return ''
        try:
            self.select(self.target(str(candidate)))
        except (Stop, OSError, ds.DraftError):
            return ''
        return str(candidate)

    def check_install_location(self, target):
        existing = ancestors(target)
        with pinned_parents(existing / '.kmad-install-check'):
            if item(target) is None:
                require_access(existing, windows.ADD_DIRECTORY, 'CANNOT_CREATE_DIRECTORY')
            else:
                with windows.open_path(target) as (_, info):
                    expected = (self.previous_stamp or {}).get('directories', {}).get('.')
                    if expected is not None:
                        require(file_identity(info) == expected, 'CHANGED', target)

    def create_install_location(self, target, created):
        existing = ancestors(target)
        if item(target) is not None:
            return
        for directory in (*reversed(target.parents), target):
            if directory == existing or not directory.is_relative_to(existing):
                continue
            with pinned_parents(directory):
                require_access(directory.parent, windows.ADD_DIRECTORY, 'CANNOT_CREATE_DIRECTORY')
                try:
                    windows.make_directory(directory, self.user)
                    private_created = True
                except PermissionError:
                    directory.mkdir()
                    private_created = False
                with windows.open_path(directory) as (_, info):
                    identity = file_identity(info)
                    created.append((directory, *identity))
                if private_created:
                    with windows.open_path(directory, windows.READ_CONTROL) as (handle, info):
                        require(file_identity(info) == identity, 'CHANGED', directory)
                        require(direct_protection(handle, directory, self.user), 'PROTECTION_FAILED', directory)
                else:
                    self.protect_managed(directory, inherit=True, identity=identity)

    @staticmethod
    def cleanup_created(created):
        for directory, *identity in reversed(created):
            try:
                if item(directory) is None:
                    continue
                with pinned_parents(directory), windows.open_path(directory, windows.DELETE, windows.READ_SHARE) as (handle, info):
                    if [info.volume, info.index_high, info.index_low] == identity and not any(directory.iterdir()):
                        windows.mark_for_deletion(handle, directory)
            except OSError:
                if item(directory) is not None and not any(directory.iterdir()):
                    raise Stop('CLEANUP_FAILED', str(directory)) from None

    def preflight(self, target, installer_hash=None, *, uninstall=False):
        require_stopped(target)
        if item(target) is not None:
            inspect_tree(target)
            if self.previous is None:
                require(not any(target.iterdir()), 'NOT_EMPTY', target)
        known = {}
        for source in (*self.previous_inventories, self.current):
            for folded, (name, checksum) in source.items():
                known.setdefault(folded, (name, set()))[1].add(checksum)
        checksums = known.setdefault(UNINSTALLER.casefold(), (UNINSTALLER, set()))[1]
        for checksum in (installer_hash, *self.registration.get('UninstallerHashes', '').split(',')):
            if checksum and re.fullmatch(r'[a-f0-9]{64}', checksum):
                checksums.add(checksum)
        for folded, (name, hashes) in known.items():
            path = target / name
            observed = self.check_file(path, hashes)
            replacement = installer_hash if folded == UNINSTALLER.casefold() else self.current.get(folded, (None, None))[1]
            if observed is not None and (uninstall or installer_hash is not None and observed != replacement):
                require_access(path, windows.DELETE, 'CANNOT_REMOVE_FILE')
        return known

    @staticmethod
    def check_file(path, hashes):
        ancestors(path)
        if item(path) is None:
            return None
        with windows.open_path(path, windows.READ_DATA, windows.READ_SHARE) as (handle, info):
            require(not info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY and info.links == 1, 'FILE_CONFLICT', path)
            observed = windows.handle_hash(handle, path)
        require(observed in hashes, 'FILE_CONFLICT', path)
        return observed

    def save_stamp(self):
        self.base.mkdir(exist_ok=True)
        require(stat.S_ISDIR(item(self.base).st_mode), 'BAD_DIRECTORY', self.base)
        item(self.stamp)
        with NamedTemporaryFile(prefix='.maintenance-', dir=self.base, delete=False, encoding='utf-8', mode='w') as stream:
            pending = Path(stream.name)
            try:
                json.dump(self.previous_stamp, stream)
                stream.close()
                pending.replace(self.stamp)
            finally:
                pending.unlink(missing_ok=True)

    def make_stamp(self, target, anchor, newly_created, first_install):
        if self.previous_stamp is None:
            self.previous_stamp = dict(schemaVersion=1, installRoot=str(target), anchor=anchor)
        self.previous_stamp.setdefault('rootKind', 'existing' if first_install else 'unknown')
        if newly_created:
            self.previous_stamp['rootKind'] = 'created'
            self.previous_stamp['directories'] = {}
            self.previous_stamp.pop('rootAcl', None)
        with windows.open_path(target) as (_, info):
            self.previous_stamp['rootIdentity'] = file_identity(info)
        self.record_created(target, self.created)

    def record_created(self, target, created):
        directories = self.previous_stamp.setdefault('directories', {})
        for path, *identity in created:
            if path.is_relative_to(target):
                directories[path.relative_to(target).as_posix()] = identity
                self.checked_directories.add(path)
        self.save_stamp()

    def note_limit(self, path, reason):
        name = path.relative_to(self.work_target).as_posix() if path.is_relative_to(self.work_target) else '.'
        self.limits[name] = reason

    def protect_managed(self, path, *, inherit=False, checksum=None, identity=None):
        """Only modify ACLs of current-user-owned, verified management objects."""
        def verify(handle, info):
            require(identity is None or file_identity(info) == identity, 'CHANGED', path)
            if checksum is not None:
                require(not info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY and info.links == 1 and
                        windows.handle_hash(handle, path) == checksum, 'CHANGED', path)

        read = windows.READ_CONTROL | (windows.READ_DATA if checksum is not None else 0)
        with pinned_parents(path):
            try:
                with windows.open_path(path, read) as (handle, info):
                    verify(handle, info)
                    owner, _, _ = windows.access_list(handle, path)
                    identity = file_identity(info)
                    if direct_protection(handle, path, self.user):
                        return True
            except OSError as error:
                if error.winerror not in (5, 1336):
                    raise
                self.note_limit(path, 'DACL_UNREADABLE')
                return False
            if owner != self.user:
                self.note_limit(path, 'OTHER_OWNER')
                return False
            opened = False
            try:
                with windows.open_path(path, read | windows.WRITE_DAC) as (handle, info):
                    opened = True
                    verify(handle, info)
                    owner, _, _ = windows.access_list(handle, path)
                    if owner != self.user:
                        self.note_limit(path, 'OTHER_OWNER')
                        return False
                    if inherit and any(path.iterdir()):
                        self.note_limit(path, 'DIRECTORY_HAS_CHILDREN')
                        return False
                    windows.set_dacl(handle, path, windows.private_dacl(self.user, inherit=inherit))
                    require(direct_protection(handle, path, self.user), 'PROTECTION_FAILED', path)
                    return True
            except PermissionError as error:
                if opened or error.winerror != 5:
                    raise Stop('PROTECTION_FAILED', str(path)) from error
                self.note_limit(path, 'NO_DACL_WRITE')
                return False

    def check_managed_directories(self, file):
        directories = self.previous_stamp['directories']
        for path in reversed(file.parents):
            if not path.is_relative_to(self.work_target) or path in self.checked_directories:
                continue
            recorded = directories.get(path.relative_to(self.work_target).as_posix())
            if recorded is not None and item(path) is not None:
                self.protect_managed(path, inherit=True, identity=recorded)
            self.checked_directories.add(path)

    @staticmethod
    def read_dacl(path):
        with windows.open_path(path, windows.READ_CONTROL) as (handle, _):
            return windows.dacl_snapshot(handle, path)

    def protect_existing_root(self, target):
        if self.previous_stamp['rootKind'] != 'existing' or any(target.iterdir()):
            return
        with pinned_parents(target):
            try:
                with windows.open_path(target, windows.READ_CONTROL) as (handle, info):
                    owner, _, _ = windows.access_list(handle, target)
                    if owner != self.user:
                        self.note_limit(target, 'OTHER_OWNER')
                        return
                    original = windows.dacl_snapshot(handle, target)
                    already_protected = direct_protection(handle, target, self.user)
                    identity = file_identity(info)
                parent_dacl = self.read_dacl(target.parent)
            except OSError as error:
                if error.winerror not in (5, 1336):
                    raise
                self.note_limit(target, 'DACL_UNREADABLE')
                return
            change = self.previous_stamp.get('rootAcl')
            if change and change['state'] != 'restored':
                if change['identity'] != identity or change['parent'] != parent_dacl:
                    self.note_limit(target, 'ACL_RECORD_CHANGED')
                    return
                if change['state'] == 'applied':
                    if change['after'] != original:
                        self.note_limit(target, 'ACL_CHANGED_SINCE_INSTALL')
                    return
                if change['before'] != original and not self.matches_private_root(target):
                    self.note_limit(target, 'ACL_CHANGED_SINCE_INSTALL')
                    return
            elif already_protected:
                return
            else:
                if not original.startswith('D:') or 'NO_ACCESS_CONTROL' in original:
                    self.note_limit(target, 'NO_RESTORABLE_DACL')
                    return
                change = dict(identity=identity, parent=parent_dacl, before=original, state='planned')
            opened = False
            try:
                with windows.open_path(target, windows.READ_CONTROL | windows.WRITE_DAC) as (handle, info):
                    opened = True
                    require(file_identity(info) == identity and not any(target.iterdir()), 'CHANGED', target)
                    require(windows.dacl_snapshot(handle, target) == original
                            and windows.access_list(handle, target)[0] == self.user, 'CHANGED', target)
                    self.previous_stamp['rootAcl'] = change
                    self.save_stamp()
                    windows.set_dacl(handle, target, windows.private_dacl(self.user, inherit=True))
                    require(direct_protection(handle, target, self.user), 'PROTECTION_FAILED', target)
                    change['after'] = windows.dacl_snapshot(handle, target)
                    change['state'] = 'applied'
                    self.save_stamp()
            except PermissionError as error:
                if opened or error.winerror != 5:
                    raise Stop('PROTECTION_FAILED', str(target)) from error
                self.note_limit(target, 'NO_DACL_WRITE')

    def matches_private_root(self, target):
        with windows.open_path(target, windows.READ_CONTROL) as (handle, _):
            owner, entries, protected = windows.access_list(handle, target)
        trusted = windows.trusted_principals(self.user, target)
        return owner == self.user and protected and bool(entries) and len(entries) == len(trusted) and all(
            kind == 0 and flags == 3 and sid in trusted and mask == 0x001F01FF
            for kind, flags, mask, sid in entries) and {entry[3] for entry in entries} == trusted

    def restore_existing_root(self, target):
        change = (self.previous_stamp or {}).get('rootAcl')
        if not change or change['state'] == 'restored':
            return False
        try:
            if change['state'] != 'applied':
                reason = 'APPLIED_STATE_UNCONFIRMED'
            elif item(target) is None or any(target.iterdir()):
                reason = 'TARGET_MISSING_OR_HAS_CHILDREN'
            else:
                with pinned_parents(target), windows.open_path(target, windows.READ_CONTROL | windows.WRITE_DAC) as (handle, info):
                    if (file_identity(info) != change['identity'] or windows.access_list(handle, target)[0] != self.user
                            or self.read_dacl(target.parent) != change['parent']
                            or windows.dacl_snapshot(handle, target) != change['after'] or any(target.iterdir())):
                        reason = 'TARGET_OR_DACL_CHANGED'
                    else:
                        windows.set_dacl(handle, target, change['before'])
                        reason = 'RESTORED' if windows.dacl_snapshot(handle, target) == change['before'] else 'READBACK_MISMATCH'
        except (OSError, Stop, ValueError):
            reason = 'RESTORE_ACCESS_OR_CHECK_FAILED'
        self.previous_stamp['aclRestoreResult'] = reason
        if reason == 'RESTORED':
            change['state'] = 'restored'
        self.save_stamp()
        return reason == 'RESTORED'

    def copy(self, source, target, hashes, checksum):
        self.check_managed_directories(target)
        observed = self.check_file(target, hashes)
        if observed == checksum:
            self.protect_managed(target, checksum=checksum)
            return
        if item(target.parent) is None:
            count = len(self.created)
            self.create_install_location(target.parent, self.created)
            self.record_created(self.work_target, self.created[count:])
        with pinned_parents(target):
            require_access(target.parent, windows.ADD_FILE, 'CANNOT_CREATE_FILE')
            pending = target.with_name('.kmad-install-' + uuid4().hex)
            pending_identity = None
            try:
                try:
                    stream = windows.make_file(pending, self.user)
                    protected = True
                except PermissionError:
                    stream = pending.open('xb')
                    protected = False
                with stream:
                    handle = msvcrt.get_osfhandle(stream.fileno())
                    info = windows.file_info(handle, pending)
                    require(info.links == 1 and not info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY, 'CHANGED', pending)
                    pending_identity = file_identity(info)
                    if protected:
                        require(windows.access_list(handle, pending)[0] == self.user and
                                direct_protection(handle, pending, self.user), 'PROTECTION_FAILED', target)
                    with source.open('rb') as data:
                        shutil.copyfileobj(data, stream)
                if not protected:
                    protected = self.protect_managed(pending, checksum=checksum, identity=pending_identity)
                    if not protected:
                        self.note_limit(target, self.limits.pop(pending.relative_to(self.work_target).as_posix()))
                access = windows.READ_DATA | (windows.READ_CONTROL if protected else 0)
                with windows.open_path(pending, access, windows.READ_SHARE | windows.DELETE_SHARE) as (handle, info):
                    require(file_identity(info) == pending_identity and info.links == 1, 'CHANGED', pending)
                    if protected:
                        require(direct_protection(handle, pending, self.user), 'PROTECTION_FAILED', target)
                    require(windows.handle_hash(handle, pending) == checksum, 'COPY_FAILED', target)
                    require(self.check_file(target, hashes) == observed, 'CHANGED', target)
                    if observed is None:
                        pending.rename(target)
                    else:
                        require_access(target, windows.DELETE, 'CANNOT_REMOVE_FILE')
                        pending.replace(target)
                with windows.open_path(target, windows.READ_CONTROL if protected else 0) as (handle, info):
                    require(file_identity(info) == pending_identity and info.links == 1, 'CHANGED', target)
                    if protected:
                        require(direct_protection(handle, target, self.user), 'PROTECTION_FAILED', target)
            finally:
                if pending_identity is not None and item(pending) is not None:
                    with windows.open_path(pending, windows.DELETE, windows.READ_SHARE) as (handle, info):
                        if file_identity(info) == pending_identity and info.links == 1:
                            windows.mark_for_deletion(handle, pending)

    def remove_files(self, target, known, retain):
        directories = set()
        for index, (folded, (name, hashes)) in enumerate(known.items()):
            if folded in retain:
                continue
            if index % 128 == 0:
                self.verify_anchor(target)
                require_stopped(target)
            path = target / name
            if item(path) is not None:
                with pinned_parents(path), windows.open_path(path, windows.READ_DATA | windows.DELETE, windows.READ_SHARE) as (handle, info):
                    require(not info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY and info.links == 1 and
                            windows.handle_hash(handle, path) in hashes, 'FILE_CONFLICT', path)
                    windows.mark_for_deletion(handle, path)
            directories.update(parent for parent in path.parents if parent.is_relative_to(target))
        for directory in sorted(directories, key=lambda value: len(value.parts), reverse=True):
            recorded = (self.previous_stamp or {}).get('directories', {}).get(directory.relative_to(target).as_posix())
            if recorded and item(directory) is not None and not any(directory.iterdir()):
                with pinned_parents(directory), windows.open_path(directory, windows.DELETE, windows.READ_SHARE) as (handle, info):
                    if file_identity(info) == recorded and not any(directory.iterdir()):
                        windows.mark_for_deletion(handle, directory)

    def install(self, target):
        target = self.target(str(target))
        self.work_target = target
        self.created.clear()
        self.limits.clear()
        self.checked_directories.clear()
        newly_created = item(target) is None
        first_install = self.previous is None
        generated = self.private / UNINSTALLER
        checksum = digest(generated)
        known = self.preflight(target, checksum)
        self.check_install_location(target)
        if first_install and not newly_created:
            self.check_empty_folder_access(target)
        shortcuts(target, 'check')
        for name, expected in self.current.values():
            source = self.private / 'payload' / name
            require(source.is_file() and digest(source) == expected, 'COPY_FAILED', name)
        anchor = self.verify_anchor(target)
        try:
            self.create_install_location(target, self.created)
            self.make_stamp(target, anchor, newly_created, first_install)
            self.check_install_location(target)
            self.protect_existing_root(target)
            self.place_payload(target, checksum, generated, known)
        except (Stop, OSError, ds.DraftError):
            self.cleanup_created(self.created)
            if self.previous_stamp is not None and item(target) is not None and not any(target.iterdir()):
                self.restore_existing_root(target)
            raise

    def place_payload(self, target, checksum, generated, known):
        register(INSTALL_KEY, InstallLocation=str(target), AppId='com.kmad.core.preview',
                 UninstallerHashes=','.join(sorted(known[UNINSTALLER.casefold()][1])))
        self.previous = target
        # Recheck before entering the replacement/removal phase. No old uninstaller is executed.
        self.verify_anchor(target)
        self.preflight(target, checksum)
        for index, (folded, (name, expected)) in enumerate(self.current.items()):
            if index % 128 == 0:
                self.verify_anchor(target)
                self.check_install_location(target)
                require_stopped(target)
            self.copy(self.private / 'payload' / name, target / name, known[folded][1], expected)
        self.copy(generated, target / UNINSTALLER, known[UNINSTALLER.casefold()][1], checksum)
        self.preflight(target, checksum)
        self.remove_files(target, known, self.current.keys() | {UNINSTALLER.casefold()})
        self.previous_stamp['protectionLimits'] = self.limits.copy()
        self.save_stamp()
        shortcuts(target, 'install')
        register(REMOVE_KEY, DisplayName=PRODUCT, DisplayVersion=self.version, InstallLocation=str(target),
                 UninstallString=f'"{target / UNINSTALLER}"', DisplayIcon=str(target / ICON), Publisher='K-MAD-Core')
        remove_value(REMOVE_KEY, 'QuietUninstallString')

    def uninstall(self, target):
        target = self.target(str(target))
        require(self.previous is not None and self.registration, 'REGISTRATION_MISMATCH', target)
        self.preflight(target, uninstall=True)
        shortcuts(target, 'inspect-uninstall')
        self.verify_anchor(target)
        known = self.preflight(target, uninstall=True)
        self.remove_files(target, known, set())
        restored = self.restore_existing_root(target)
        shortcuts(target, 'uninstall')
        remove_registration(REMOVE_KEY)
        remove_registration(INSTALL_KEY)
        return restored


def main():
    private, result, action, *argument = sys.argv[1:]
    out = Path(result)
    detail = ''
    alternate = ''
    try:
        with single_maintenance():
            maintenance = Maintenance(Path(private))
            if action == 'inspect':
                response = str(maintenance.previous or '')
            else:
                requested = Path(argument[0]).read_text(encoding='utf-16-le')
                if action == 'browse-parent':
                    parent = Path(requested)
                    child = parent if parent.name.casefold() == PRODUCT.casefold() else parent / PRODUCT
                    require(ancestors(child) == parent or child == parent, 'BAD_DIRECTORY', parent)
                    requested = str(child)
                target = maintenance.target(requested)
                if action == 'install':
                    maintenance.install(target)
                elif action == 'uninstall':
                    restored = maintenance.uninstall(target)
                    detail = 'RETAINED_RESOURCES' if item(target / 'resources') is not None else 'RETAINED_IDENTITY'
                    if restored:
                        detail += '_ACL'
                    elif maintenance.previous_stamp and maintenance.previous_stamp.get('rootAcl', {}).get('state') in ('planned', 'applied'):
                        detail += '_ACL_UNCONFIRMED'
                else:
                    require(action in ('select', 'browse', 'browse-parent'), 'UNKNOWN_ACTION')
                    maintenance.select(target)
                response = str(target)
        message = f'OK\r\n{response}'
    except Stop as exc:
        message = f'{exc.args[0]}\r\n{exc.args[1]}'
        if len(exc.args) == 3:
            detail = exc.args[2]
        if (action in ('select', 'browse', 'browse-parent') and 'requested' in locals() and
                exc.args[0] in ('BAD_DIRECTORY', 'DRIVE_ROOT', 'NOT_EMPTY',
                                'CANNOT_CREATE_DIRECTORY', 'CANNOT_CREATE_FILE')):
            alternate = maintenance.alternative(requested)
    except (OSError, ValueError, KeyError, TypeError, IndexError, ds.DraftError) as exc:
        detail = getattr(exc, 'filename', None) or (str(target) if 'target' in locals() else '')
        message = f'CHECK_OR_COPY_FAILED\r\n{detail}'
        detail = ''
    out.write_text(f'{message}\r\n{detail}\r\n{alternate}\r\n', encoding='utf-16-le', newline='')
    return 0 if message.startswith('OK\r\n') else 2


if __name__ == '__main__':
    sys.exit(main())
