"""FUR C file backend for the existing DraftStore operations (noncanonical).

The workspace validator and update/revision rules remain in DraftStore.
All callers serialize through the same document lock. No adoption API here.
"""
from __future__ import annotations

import copy
import hashlib
import os
from pathlib import Path
import tempfile
import time
import uuid
import threading
from contextvars import ContextVar
from contextlib import contextmanager

from . import draft_store as ds

DOCUMENT_LIMIT = 17 * 1024 * 1024
_held = threading.local()
_file_guard = ContextVar('kmad_file_guard', default=None)
_effect_guard = ContextVar('kmad_project_effect_guard', default=None)


@contextmanager
def file_guard(check):
    token = _file_guard.set(check)
    try: yield
    finally: _file_guard.reset(token)


def check_handle(path, stream):
    check = _file_guard.get()
    if check is not None: check(path, stream)


def check_effect_path(path):
    check = _effect_guard.get()
    if check is not None:
        check(path)


@contextmanager
def effect_guard(check):
    previous = _effect_guard.get()

    def guarded(path):
        check()
        if previous is not None:
            previous(path)

    token = _effect_guard.set(guarded)
    try:
        yield
    finally:
        _effect_guard.reset(token)

def holds_lock(path):
    return str(Path(path).resolve()).lower() in getattr(_held, "paths", set())


def safe_path(path):
    p = Path(path)
    check = _file_guard.get()
    if check is not None: check(p)
    ds.safe_root(p.parent)
    ds.need(p.is_absolute() and ':' not in p.name and p.name not in ('.', '..')
            and not p.name.endswith((' ', '.')), 'UNSAFE_ROOT')
    ds.safe_file(p)
    if p.exists():
        ds.need(p.stat().st_nlink == 1, 'UNSAFE_ROOT', 'Hard-linked files are not supported')
    return p


@contextmanager
def locked(path, *, timeout=2):
    import msvcrt
    p = safe_path(path)
    key = str(p.resolve()).lower()
    ds.need(not holds_lock(p), 'LOCK_REENTRY')
    check_effect_path(p)
    try:
        with p.open('xb') as f:
            check_handle(p, f)
            check_effect_path(p)
            f.write(b'\0')
    except FileExistsError:
        pass
    safe_path(p)
    with p.open('r+b') as f:
        check_handle(p, f)
        start = time.monotonic()
        while True:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                ds.need(time.monotonic() - start < timeout, 'BUSY')
                time.sleep(.02)
        try:
            if not hasattr(_held, 'paths'):
                _held.paths = set()
            _held.paths.add(key)
            yield
        finally:
            _held.paths.discard(key)
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def replace_file(path, candidate, backup):
    import ctypes
    from ctypes import wintypes
    fn = ctypes.WinDLL('kernel32', use_last_error=True).ReplaceFileW
    fn.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                   wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    fn.restype = wintypes.BOOL
    if not fn(str(path), str(candidate), str(backup), 0, None, None):
        raise ctypes.WinError(ctypes.get_last_error())


def publish(path, value, previous, validator, before_publish=lambda: None):
    """Called under the caller's lock. Retain uncertain candidates/backups."""
    path = safe_path(path)
    validator(value)
    raw = ds.encode(value)
    ds.need((path.read_bytes() if path.exists() else None) == previous, 'STALE')
    # Candidate bytes are a real preliminary effect even when the later CAS or
    # cancellation prevents publishing the formal document.
    check_effect_path(path)
    ds.effect_started()
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + '.', suffix='.tmp')
    candidate = Path(name)
    with os.fdopen(fd, 'wb') as f:
        check_handle(candidate, f)
        check_effect_path(candidate)
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    validator(ds.decode(candidate.read_bytes(), DOCUMENT_LIMIT))
    ds.need((path.read_bytes() if path.exists() else None) == previous, 'STALE')
    before_publish()
    from .project_source_scan import before_effect_publish
    before_effect_publish()
    check_effect_path(path)
    ds.effect_started()
    try:
        if previous is None:
            os.rename(candidate, path)  # Windows no-overwrite, same directory.
        else:
            try:
                os.replace(candidate, path)
            except PermissionError as exc:
                if getattr(exc, 'winerror', None) != 5:
                    raise
                ds.need(path.read_bytes() == previous, 'STALE')
                backup = Path(str(candidate) + '.prior')
                ds.need(not backup.exists(), 'STALE')
                check_effect_path(path)
                replace_file(path, candidate, backup)
                ds.need(backup.read_bytes() == previous, 'COMMIT_UNKNOWN')
        ds.need(path.read_bytes() == raw, 'COMMIT_UNKNOWN')
    except OSError as exc:
        raise ds.DraftError('COMMIT_UNKNOWN',
                            'Publication could not be confirmed; preserve recovery artifacts and read the original operation before retry') from exc


def validate_origin(origin):
    if origin is not None:
        ds.exact(origin, ('kind', 'workspaceId', 'projectId', 'savedRevision', 'sourceSha256', 'sourcePath'))
        ds.need(origin['kind'] == 'fur-b-workspace')
        ds.uid(origin['workspaceId']); ds.uid(origin['projectId'])
        ds.integer(origin['savedRevision']); ds.text(origin['sourcePath'])
        ds.need(type(origin['sourceSha256']) is str and len(origin['sourceSha256']) == 64 and
                all(c in '0123456789abcdef' for c in origin['sourceSha256']))


def validate_document(value):
    if type(value) is dict and value.get("schemaVersion") == 4:
        from .project_work import validate_document as common_validate
        return common_validate(value)
    v2 = type(value) is dict and type(value.get('schemaVersion')) is int and value['schemaVersion'] in (2, 3)
    ds.exact(value, ('kind', 'schemaVersion', 'documentId', 'documentRevision',
                     'workspace', 'origin', 'adoptionRef') + (('revisionState',) if v2 else ())
             + (('participantHistory',) if 'participantHistory' in value else ())
             + (('execution',) if 'execution' in value else ())
             + (('design',) if 'design' in value else ())
             + (('implementation',) if 'implementation' in value else ())
             + (('completion',) if 'completion' in value else ())
             + (('targetCodeBinding',) if 'targetCodeBinding' in value else ()))
    if 'targetCodeBinding' in value:
        from .project_target_binding import validate as validate_binding
        validate_binding(value['targetCodeBinding'])
    if 'design' in value:
        from .project_design import validate_state as validate_design
        validate_design(value['design'])
    if 'implementation' in value:
        from .project_implementation import validate_state as validate_implementation
        validate_implementation(value['implementation'])
    if 'completion' in value:
        from .project_completion import validate_state as validate_completion
        validate_completion(value['completion'])
    if 'participantHistory' in value:
        from .project_lineage import validate
        validate(value['participantHistory'])
    if 'execution' in value:
        from .project_execution import validate_state
        validate_state(value['execution'])
    ds.need(value['kind'] == 'kmad-project')
    if not v2: ds.version(value['schemaVersion'])
    ds.uid(value['documentId'])
    ds.integer(value['documentRevision'])
    w = value['workspace']
    ds.workspace(w)
    ds.need(len(w['projects']) == 1 and w['selectedProjectId'] == w['projects'][0]['id'])
    validate_origin(value['origin'])
    ref = value['adoptionRef']
    if ref is not None:
        ds.exact(ref, ('definitionDigest', 'instanceId', 'documentPath'))
        ds.need(ref['instanceId'] == 'project-' + value['documentId'])
        ds.text(ref['documentPath'])
        ds.need(type(ref['definitionDigest']) is str and len(ref['definitionDigest']) == 64
                and all(c in '0123456789abcdef' for c in ref['definitionDigest']))
    if v2:
        from .project_revision import validate_state
        ds.need(ref is not None)
        validate_state(value['revisionState'])
        state = value['revisionState']
        ds.need(state['documentId'] == value['documentId'] and state['projectId'] == w['selectedProjectId']
                and state['instanceId'] == ref['instanceId'] and state['documentPath'] == ref['documentPath'], 'IDENTITY_MISMATCH')
        ds.need(state['stateRevision'] > 0)
        ds.need((value['schemaVersion'] == 2 and state['schemaVersion'] == 1 and state['source']['schemaVersion'] == 2) or (value['schemaVersion'] == 3 and state['schemaVersion'] == 2))
    ds.need(len(ds.encode(value)) <= (16*1024*1024 if v2 else DOCUMENT_LIMIT), 'SIZE_LIMIT')


class ProjectDocument(ds.DraftStore):
    def __init__(self, path, *, writable=False):
        self.path = safe_path(path)
        ds.need(self.path.suffix.lower() == '.kmad', 'INVALID_INPUT')
        self.root = self.path.parent
        self.lockpath = Path(str(self.path) + '.lock')
        self.data = Path(str(self.path) + '.data')
        self.writable = writable
        self.document = None

    def has_adoption_data(self):
        if not self.data.exists():
            return False
        ds.safe_root(self.data)
        if (self.data / 'recovery').exists():
            ds.safe_root(self.data / 'recovery')
        from .project_adoption import validate_sidecar
        validate_sidecar(self)
        return any(p.name not in ('recovery','sharing', *(['revision'] if self.document.get('schemaVersion') == 4 else [])) for p in self.data.iterdir())

    @contextmanager
    def _locked(self, create=False):
        with self.guard_place(), locked(self.lockpath):
            check_effect_path(self.path)
            yield

    def guard_place(self):
        from contextlib import nullcontext
        from .project_location import project_directory_identity

        paths = getattr(self, 'runtime_paths', None)
        identity = getattr(self, 'project_parent_identity', None)

        @contextmanager
        def guarded():
            with paths.guard(self.path.parent) if paths else nullcontext():
                if identity is None:
                    yield
                    return

                previous = _effect_guard.get()

                def check(path):
                    if Path(path).is_relative_to(self.path.parent):
                        ds.need(project_directory_identity(self.path.parent) == identity,
                                'PROJECT_LOCATION_CHANGED')
                    if previous is not None:
                        previous(path)

                # Per-file path and handle checks still apply. Recheck the
                # selected parent at the operation boundary and before effects.
                check(self.path)
                token = _effect_guard.set(check)
                try:
                    yield
                finally:
                    _effect_guard.reset(token)

        return guarded()

    def _load(self, *, validate_target=True):
        paths = getattr(self, 'runtime_paths', None)
        with safe_path(self.path).open('rb') as stream:
            if paths:
                paths.check_path(self.path, stream)
            raw = stream.read(DOCUMENT_LIMIT + 1)
        value = ds.decode(raw, DOCUMENT_LIMIT)
        validate_document(value)
        if getattr(paths, 'binding', None):
            from .project_location import check_identity
            check_identity(paths, self.path, value)
            from .project_instance import check_target
            selection = value.get('targetCodeBinding', {}).get('selection')
            if validate_target and selection:
                check_target(self, selection['rootPath'], saved=True, expected=selection['gitMetadata'],
                             confirmed=value['targetCodeBinding'].get('confirmationSource') == 'native')
        self.document = value

        self._loaded_raw = raw
        self._loaded_document = value
        return value['workspace'], raw

    def reuse_loaded(self):
        """Under the document lock, reuse validated bytes rather than parse N times.

        Writers copy documents; replacing the in-memory document also invalidates
        this cache. Disk bytes are still checked at every critical refresh.
        """
        ds.need(holds_lock(self.lockpath), 'LOCK_CONTEXT_REQUIRED')
        with safe_path(self.path).open('rb') as stream:
            raw = stream.read(DOCUMENT_LIMIT + 1)
        if (raw != getattr(self, '_loaded_raw', None) or
                self.document is not getattr(self, '_loaded_document', None)):
            self._load()

    def _publish(self, w, old, cancelled=None):
        ds.need(self.writable, 'READ_ONLY')
        ds.need(cancelled is None or not cancelled.is_set(), 'CANCELLED')
        ds.need(self.document['adoptionRef'] is None and not self.has_adoption_data(), 'ALREADY_ADOPTED')
        value = copy.deepcopy(self.document)
        from .project_lineage import empty, merge, key
        context = getattr(self, 'participant', None)
        if context is not None:
            value['participantHistory'] = merge(value.get('participantHistory', empty(True)),
                dict(contributors=[key(context.provenance())], unknown=False))
        elif 'participantHistory' in value and w['projects'][0]['working']['content'] != value['workspace']['projects'][0]['working']['content']:
            value['participantHistory'] = merge(value['participantHistory'], empty(True))
        value['workspace'] = w
        value['documentRevision'] += 1
        publish(self.path, value, old, validate_document,
                lambda: ds.need(cancelled is None or not cancelled.is_set(), 'CANCELLED'))
        self.document = value
        ds.effect_committed()

    def create(self, name, *, project=None, origin=None, before_publish=lambda: None):
        ds.need(self.writable, 'READ_ONLY')
        ds.text(name, 200)
        with self._locked(create=True):
            ds.need(not self.path.exists() and not self.data.exists(), 'ALREADY_EXISTS')
            if project is None:
                c = dict(schemaVersion=1, name=name, context={k: '' for k in ds.CONTEXT},
                         capabilities=[], processes=[], sources=[], cells=[])
                project = dict(id=str(uuid.uuid4()), working=dict(revision=1, content=c), saved=None)
            w = dict(kind='kmad-draft-workspace', schemaVersion=1, workspaceId=str(uuid.uuid4()),
                     revision=1, selectionEpoch=1, selectedProjectId=project['id'], projects=[project])
            value = dict(kind='kmad-project', schemaVersion=4, commonStateRef=None, documentId=str(uuid.uuid4()),
                         documentRevision=1, workspace=w, origin=origin, adoptionRef=None)
            if project['saved'] is None:
                value['participantHistory'] = dict(contributors=[], unknown=False)
            publish(self.path, value, None, validate_document, before_publish)
            self.document = value
            return value

    def operate_locked(self, operation, arguments, cancelled=None):
        ds.need(operation in ('list', 'read', 'propose', 'update', 'save'), 'INVALID_INPUT')
        w, raw = self._load()
        if operation == 'read':
            ds.need(self.document['adoptionRef'] is None, 'ADOPTED_USE_REVISION_READ',
                    'Use kmad_revision_read for current source; kmad_read_cognition for assessments; kmad_revision_history/resolve for history')
        if operation in ('update', 'save'):
            ds.need(self.writable, 'READ_ONLY')
        if operation in ('propose', 'update', 'save'):
            ds.need(self.document['adoptionRef'] is None and not self.has_adoption_data(), 'ALREADY_ADOPTED')
        return self._operate(operation, arguments, w, raw, cancelled)


def import_saved(source, project_id, destination):
    source = safe_path(source)
    ds.need(source.name == 'workspace.json', 'INVALID_INPUT')
    store = ds.DraftStore(source.parent)
    with store._locked():
        w, raw = store._load()
        p = next((p for p in w['projects'] if p['id'] == project_id), None)
        ds.need(p is not None and p['saved'] is not None, 'NOT_SAVED')
        project = dict(id=p['id'], working=copy.deepcopy(p['saved']), saved=copy.deepcopy(p['saved']))
        origin = dict(kind='fur-b-workspace', workspaceId=w['workspaceId'], projectId=p['id'],
                      savedRevision=p['saved']['revision'], sourceSha256=hashlib.sha256(raw).hexdigest(),
                      sourcePath=str(source))
    ds.need(source.read_bytes() == raw, 'STALE')
    return ProjectDocument(destination, writable=True).create(
        project['working']['content']['name'], project=project, origin=origin,
        before_publish=lambda: ds.need(source.read_bytes() == raw, 'STALE'))
