"""Noncanonical, Windows-local DraftStore. No canonical modules or callbacks."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
import uuid
import threading
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar

_effect = ContextVar('kmad_operation_effect', default=None)


class OperationEffect(dict):
    """One small holder per admitted operation, owned until its worker actually exits.

    A stuck worker retains this fixed-size holder until process exit. We do not
    expire a live writer's effect or release its admission gate on reply timeout.
    There is no global holder registry, payload, exception, or document reference.
    """
    def __init__(self, operation, write, entry, role):
        super().__init__(state='not-executed', operation=operation)
        self.write, self.entry, self.role = write, entry, role
        self.trace_id = str(uuid.uuid4())
        self.lock = threading.Lock()
        self.events = 0
        self.worker_owned = False

    def snapshot(self):
        with self.lock:
            return dict(self)


@contextmanager
def operation_effect(operation, *, write=True, entry='native', role=None):
    """Borrow the same logical operation without acquiring any business lock."""
    from .project_protocol import INPUTS
    known = set(INPUTS) | {'connection_check', 'orientation', 'guide', 'connection_guide',
        'remote_input', 'remote_result', 'adopt', 'recover', 'revision-adopt', 'decision-confirm',
        'plan-confirm', 'design-confirm', 'implementation-confirm', 'completion-confirm',
        'work-read', 'work-list', 'work-preview', 'work-confirm', 'outcome-lifecycle-preview', 'outcome-lifecycle-confirm',
        'view', 'progress-history', 'progress-detail', 'plan-preview', 'design-preview',
        'implementation-preview', 'completion-preview', 'revision-preview', 'decision-preview'}
    operation = operation if type(operation) is str and operation in known else 'unknown'
    entry = entry if entry in ('native', 'role-bridge', 'role-stdio', 'remote-service', 'remote-stdio', 'remote-http') else 'native'
    role = role if role in ('author', 'reviewer', 'strategy', 'operator') else None
    prior = _effect.get()
    if prior is not None and prior['operation'] == operation:
        if role is not None and prior.role is None:prior.role = role
        yield prior
        return
    value = OperationEffect(operation, write, entry, role)
    token = _effect.set(value)
    from .project_diagnostics import emit
    emit(value, 'start')
    try:
        yield value
    finally:
        emit(value, 'delivery-end', terminal=not value.worker_owned)
        _effect.reset(token)


def effect_started():
    value = _effect.get()
    if value is not None and value.write:
        with value.lock:
            if value['state'] != 'committed':
                value['state'] = 'unknown'
        from .project_diagnostics import emit
        emit(value, 'publication')


def effect_committed():
    value = _effect.get()
    if value is not None and value.write:
        with value.lock:
            value['state'] = 'committed'
        from .project_diagnostics import emit
        emit(value, 'commit')

WIRE_LIMIT = 4 * 1024 * 1024
STORE_LIMIT = 16 * 1024 * 1024
CONTENT_LIMIT = 2 * 1024 * 1024
MAX_INT = 2**53 - 1
CONTEXT = ('purpose', 'target', 'users', 'constraints', 'prohibitions', 'currentSituation')
MUTATIONS = frozenset(('new', 'open', 'update', 'save'))
WRONG_FOLDER_MESSAGE = (
    'このフォルダはK-MAD Draftの保存場所ではありません。'
    '新しいProjectには、専用の空のローカルフォルダを作成して選んでください。'
    '保存したDraftを開く場合は、その保存先フォルダを選び直してください。')


class DraftError(ValueError):
    def __init__(self, code, message=None, **metadata):
        self.code = code
        self.message = message or code
        self.metadata = metadata
        super().__init__(self.message)

    def payload(self):
        result = dict(ok=False, error=dict(code=self.code, message=self.message), **self.metadata)
        if _effect.get() is not None or 'effect' in self.metadata:
            from .project_plan_validation import owner_details
            scope=_effect.get()
            details=owner_details(self.code,actor=scope.role if scope is not None else None)
            if details is not None:result['error']['details']=details
        return result


def need(value, code='INVALID_INPUT', message=None):
    if not value:
        raise DraftError(code, message)


def exact(value, fields):
    need(type(value) is dict and set(value) == set(fields))


def integer(value, minimum=1):
    need(type(value) is int and minimum <= value <= MAX_INT)


def text(value, limit=4000, empty=False):
    need(type(value) is str and len(value) <= limit and (empty or bool(value.strip())))
    try:
        value.encode('utf-8', errors='strict')
    except UnicodeError:
        raise DraftError('INVALID_INPUT') from None


def uid(value):
    need(type(value) is str)
    try:
        parsed = uuid.UUID(value)
        need(parsed.version == 4 and str(parsed) == value)
    except (ValueError, AttributeError):
        raise DraftError('INVALID_INPUT') from None


def axis_id(value):
    need(type(value) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}', value))


def encode(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise DraftError('INVALID_INPUT') from None


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def decode(raw, limit=WIRE_LIMIT):
    need(len(raw) <= limit, 'SIZE_LIMIT', f'JSON limit: {limit} bytes')
    def pairs(items):
        result = {}
        for key, value in items:
            need(key not in result)
            result[key] = value
        return result
    def constant(_):
        raise DraftError('INVALID_INPUT')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_constant=constant)
        def walk(v, depth=0):
            need(depth <= 16, 'SIZE_LIMIT', 'JSON depth limit: 16')
            if isinstance(v, dict):
                for k, item in v.items():
                    text(k, WIRE_LIMIT, True)
                    walk(item, depth + 1)
            elif isinstance(v, list):
                for item in v:
                    walk(item, depth + 1)
            elif isinstance(v, str):
                text(v, WIRE_LIMIT, True)
        walk(value)
        return value
    except (ValueError, UnicodeError, RecursionError) as exc:
        if isinstance(exc, DraftError):
            raise
        raise DraftError('INVALID_INPUT') from None


def version(v):
    need(type(v) is int and v == 1, 'UNSUPPORTED_SCHEMA')


def content(c, *, input_diagnostics=False):
    from .project_plan_validation import diagnostic_field
    with diagnostic_field('/content','matrix-fields','documented Matrix fields only','strategy') if input_diagnostics else nullcontext():
        exact(c, ('schemaVersion', 'name', 'context', 'capabilities', 'processes', 'sources', 'cells'))
    version(c['schemaVersion'])
    with diagnostic_field('/content/name','matrix-name','nonblank text, at most 200 characters','strategy') if input_diagnostics else nullcontext():
        text(c['name'], 200)
    axes = []
    for key in ('capabilities', 'processes'):
        need(type(c[key]) is list and len(c[key]) <= 32, 'SIZE_LIMIT', 'Axis limit: 32')
        ids = set()
        for a in c[key]:
            exact(a, ('id', 'name', 'meaning'))
            axis_id(a['id']); text(a['name'], 200); text(a['meaning'])
            need(a['id'] not in ids)
            ids.add(a['id'])
        axes.append(ids)
    need(bool(axes[0]) == bool(axes[1]))
    exact(c['context'], CONTEXT)
    for val in c['context'].values():
        text(val, empty=not axes[0])
    need(type(c['sources']) is list and len(c['sources']) <= 128, 'SIZE_LIMIT', 'Source limit: 128')
    sources = {}
    for source in c['sources']:
        exact(source, ('id', 'kind', 'locator', 'scope', 'note'))
        axis_id(source['id']); need(source['id'] not in sources)
        need(source['kind'] in ('user', 'reference', 'observation', 'hypothesis'))
        for key in ('locator', 'scope', 'note'):
            text(source[key])
        sources[source['id']] = source
    need(type(c['cells']) is list and len(c['cells']) <= 1024, 'SIZE_LIMIT', 'Cell limit: 1024')
    seen = set()
    for cell in c['cells']:
        exact(cell, ('capabilityId', 'processId', 'applies', 'meaning', 'condition', 'rationale',
                     'sourceIds', 'epistemic', 'initialStatus'))
        axis_id(cell['capabilityId']); axis_id(cell['processId'])
        key = (cell['capabilityId'], cell['processId'])
        need(key not in seen and key[0] in axes[0] and key[1] in axes[1])
        seen.add(key)
        need(cell['applies'] in ('YES', 'NO'))
        text(cell['rationale'])
        for k in ('meaning', 'condition'):
            text(cell[k], empty=cell['applies'] == 'NO')
        need(cell['epistemic'] in ('observed', 'hypothesis', 'unconfirmed'))
        need(cell['initialStatus'] in ('unassessed', 'gap-candidate', 'achieved-candidate'))
        ids = cell['sourceIds']
        need(type(ids) is list and len(ids) <= 128)
        for i in ids:
            axis_id(i); need(i in sources)
        need(len(set(ids)) == len(ids) and (ids or cell['epistemic'] == 'unconfirmed'))
        observed = any(sources[i]['kind'] == 'observation' for i in ids)
        need(cell['epistemic'] != 'observed' or observed)
        need(cell['applies'] != 'NO' or cell['initialStatus'] == 'unassessed')
        need(cell['initialStatus'] != 'achieved-candidate' or
             (cell['applies'] == 'YES' and cell['epistemic'] == 'observed' and observed))
    need(seen == {(a, b) for a in axes[0] for b in axes[1]})
    need(len(encode(c)) <= CONTENT_LIMIT, 'SIZE_LIMIT', 'Content limit: 2 MiB')


def workspace(w):
    exact(w, ('kind', 'schemaVersion', 'workspaceId', 'revision', 'selectionEpoch',
              'selectedProjectId', 'projects'))
    need(w['kind'] == 'kmad-draft-workspace'); version(w['schemaVersion'])
    uid(w['workspaceId']); integer(w['revision']); integer(w['selectionEpoch'], 0)
    need(type(w['projects']) is list and len(w['projects']) <= 16, 'SIZE_LIMIT', 'Project limit: 16')
    ids = set()
    for p in w['projects']:
        exact(p, ('id', 'working', 'saved')); uid(p['id'])
        need(p['id'] not in ids); ids.add(p['id'])
        for name in ('working', 'saved'):
            snap = p[name]
            if name == 'saved' and snap is None:
                continue
            exact(snap, ('revision', 'content')); integer(snap['revision']); content(snap['content'])
        if p['saved'] is not None:
            need(p['saved']['revision'] <= p['working']['revision'])
            if p['saved']['revision'] == p['working']['revision']:
                need(digest(p['saved']['content']) == digest(p['working']['content']))
    need(w['selectedProjectId'] is None or w['selectedProjectId'] in ids)
    need(len(encode(w)) <= STORE_LIMIT, 'SIZE_LIMIT', 'Workspace limit: 16 MiB')


def safe_root(root):
    need(os.name == 'nt', 'UNSAFE_ROOT', 'Draft modeはWindowsのみ対応です。')
    value = os.fspath(root)
    need(type(value) is str and re.match(r'^[A-Za-z]:[\\/]', value) and
         ':' not in value[2:] and not value.startswith(('\\\\', '//')),
         'UNSAFE_ROOT', '通常のlocal専用folderを指定してください。')
    p = Path(value)
    need('..' not in p.parts and all(not part.endswith((' ', '.')) for part in p.parts[1:]),
         'UNSAFE_ROOT')
    for item in [*reversed(p.parents), p]:
        try:
            s = item.lstat()
        except FileNotFoundError:
            need(item == p, 'UNSAFE_ROOT')
            continue
        need(not (s.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT),
             'UNSAFE_ROOT', 'reparse/sync経路は利用できません。通常local folderを選んでください。')
        need(stat.S_ISDIR(s.st_mode), 'UNSAFE_ROOT')
    return p


def safe_file(p):
    try:
        s = p.lstat()
    except FileNotFoundError:
        return
    need(stat.S_ISREG(s.st_mode) and not
         (s.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT), 'UNSAFE_ROOT')


def expected(w, p=None):
    return dict(workspaceId=w['workspaceId'] if w else None,
                workspaceRevision=w['revision'] if w else 0,
                selectionEpoch=w['selectionEpoch'] if w else 0,
                projectId=p['id'] if p else None,
                projectRevision=p['working']['revision'] if p else None)


def summary(w):
    return dict(workspaceId=w['workspaceId'] if w else None,
                workspaceRevision=w['revision'] if w else 0,
                selectionEpoch=w['selectionEpoch'] if w else 0,
                selectedProjectId=w['selectedProjectId'] if w else None)


def receipt(w, p):
    return dict(**{k: v for k, v in summary(w).items() if k != 'selectedProjectId'},
                projectId=p['id'], workingRevision=p['working']['revision'],
                savedRevision=p['saved']['revision'] if p['saved'] else None,
                dirty=p['saved'] != p['working'], contentDigest=digest(p['working']['content']))


def listing(w):
    return dict(**summary(w), projects=[
        dict(id=p['id'], name=p['working']['content']['name'],
             workingRevision=p['working']['revision'],
             savedRevision=p['saved']['revision'] if p['saved'] else None,
             dirty=p['saved'] != p['working']) for p in (w['projects'] if w else [])])


def changes(old, new):
    result = {}
    for axis in ('capabilities', 'processes'):
        before = {x['id'] for x in old[axis]}; after = {x['id'] for x in new[axis]}
        result[axis] = dict(added=sorted(after-before), removed=sorted(before-after))
    before = {(c['capabilityId'], c['processId']): c for c in old['cells']}
    after = {(c['capabilityId'], c['processId']): c for c in new['cells']}
    result['changedCells'] = [list(k) for k in sorted(before.keys() | after.keys())
                              if before.get(k) != after.get(k)]
    return result


class DraftStore:
    def __init__(self, root, *, writable=False):
        self.root = safe_root(root)
        self.path = self.root / 'workspace.json'
        self.lockpath = self.root / 'workspace.lock'
        self.writable = writable

    def _empty(self):
        if not self.root.exists():
            return True
        return all(p.name == 'workspace.lock' for p in self.root.iterdir())

    @contextmanager
    def _locked(self, create=False):
        import msvcrt
        safe_root(self.root); safe_file(self.path); safe_file(self.lockpath)
        need(self.root.is_dir(), 'NOT_FOUND', '専用folderを先に選択/作成してください。')
        if not self.lockpath.exists():
            need(create and not self.path.exists() and self._empty(), 'STORE_INVALID',
                 '保存原稿の構成が不正です（ロックファイルがありません）。自動修復しません。'
                 if self.path.exists() else WRONG_FOLDER_MESSAGE)
            try:
                with self.lockpath.open('xb') as f:
                    f.write(b'\0')
            except FileExistsError:
                pass
        safe_file(self.lockpath)
        with self.lockpath.open('r+b') as lock:
            start = time.monotonic()
            while True:
                try:
                    lock.seek(0); msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    need(time.monotonic()-start < 2, 'BUSY')
                    time.sleep(.025)
            try:
                yield
            finally:
                lock.seek(0); msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)

    def _load(self):
        safe_root(self.root); safe_file(self.path)
        if not self.path.exists():
            need(self._empty(), 'STORE_INVALID', WRONG_FOLDER_MESSAGE)
            return None, None
        try:
            with self.path.open('rb') as f:
                raw = f.read(STORE_LIMIT + 1)
            w = decode(raw, STORE_LIMIT); workspace(w)
            return w, raw
        except DraftError as exc:
            raise DraftError('STORE_INVALID', '保存原稿が不正です。自動修復しません。') from exc

    def _publish(self, w, old, cancelled=None):
        workspace(w); raw = encode(w)
        fd, name = tempfile.mkstemp(prefix='workspace.', suffix='.tmp', dir=self.root)
        tmp = Path(name); replaced = False
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(raw); f.flush(); os.fsync(f.fileno())
            workspace(decode(tmp.read_bytes(), STORE_LIMIT))
            start = time.monotonic()
            for attempt in range(4):
                need(cancelled is None or not cancelled.is_set(), 'INVALID_INPUT', 'Cancelled before commit')
                if attempt:
                    time.sleep((.1, .2, .4)[attempt-1])
                    need(time.monotonic()-start < 1, 'PERSIST_FAILED')
                safe_root(self.root); safe_file(self.path); safe_file(tmp)
                need((self.path.read_bytes() if self.path.exists() else None) == old, 'STALE')
                need(tmp.read_bytes() == raw, 'PERSIST_FAILED')
                need(cancelled is None or not cancelled.is_set(), 'INVALID_INPUT', 'Cancelled before commit')
                try:
                    os.replace(tmp, self.path)
                    replaced = True
                    break
                except PermissionError as exc:
                    if exc.winerror not in (5, 32, 33) or attempt == 3:
                        raise
            need(replaced, 'PERSIST_FAILED')
            checked, actual = self._load()
            need(actual == raw and checked == w, 'COMMIT_UNKNOWN')
        except (OSError, DraftError) as exc:
            if replaced:
                raise DraftError('COMMIT_UNKNOWN') from exc
            if isinstance(exc, DraftError):
                raise
            raise DraftError('PERSIST_FAILED') from exc
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    raise DraftError('COMMIT_UNKNOWN' if replaced else 'PERSIST_FAILED',
                                     '候補tempの後片付けに失敗しました。')

    def execute(self, operation, args, cancelled=None):
        try:
            safe_root(self.root); safe_file(self.path); safe_file(self.lockpath)
            need(len(encode(args)) <= WIRE_LIMIT, 'SIZE_LIMIT')
            fields = {'list': (), 'snapshot': ('workspaceId',),
                      'new': ('expected', 'name'), 'open': ('expected', 'projectId'),
                      'read': ('workspaceId', 'projectId', 'selectionEpoch', 'snapshot'),
                      'propose': ('expected', 'content'), 'update': ('expected', 'content'),
                      'save': ('expected',)}
            need(operation in fields)
            exact(args, fields[operation])
            need(operation not in MUTATIONS or self.writable, 'READ_ONLY')
            # Initial empty reads never create a directory or lock.
            if operation in ('list', 'snapshot') and not self.path.exists() and self._empty():
                if operation == 'snapshot':
                    need(args['workspaceId'] is None, 'WORKSPACE_MISMATCH')
                return dict(ok=True, **listing(None), **({'selected': None} if operation == 'snapshot' else {}))
            with self._locked(create=operation == 'new'):
                w, old = self._load()
                need(cancelled is None or not cancelled.is_set(), 'INVALID_INPUT', 'Cancelled before commit')
                result = self._operate(operation, args, w, old, cancelled)
                need(len(encode(result)) <= WIRE_LIMIT, 'SIZE_LIMIT')
                return result
        except DraftError as exc:
            return exc.payload()
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            return DraftError('PERSIST_FAILED', '保存場所を読み書きできません。').payload()

    def _operate(self, op, args, w, old, cancelled=None):
        if op == 'list':
            return dict(ok=True, **listing(w))
        need(w is not None or op == 'new', 'NOT_FOUND')
        p = next((p for p in w['projects'] if p['id'] == w['selectedProjectId']), None) if w else None
        if op == 'snapshot':
            need(args['workspaceId'] is None or args['workspaceId'] == w['workspaceId'], 'WORKSPACE_MISMATCH')
            return dict(ok=True, **listing(w), selected=(
                dict(**receipt(w, p), content=p['working']['content']) if p else None))
        if op == 'read':
            uid(args['workspaceId']); uid(args['projectId']); integer(args['selectionEpoch'], 0)
            need(args['workspaceId'] == w['workspaceId'], 'WORKSPACE_MISMATCH')
            need(p and p['id'] == args['projectId'] and args['selectionEpoch'] == w['selectionEpoch'], 'NOT_SELECTED')
            need(args['snapshot'] in ('working', 'saved'))
            snap = p[args['snapshot']]; need(snap is not None, 'NOT_SAVED')
            return dict(ok=True, **{**receipt(w, p), 'contentDigest': digest(snap['content'])},
                        snapshot=args['snapshot'], revision=snap['revision'], content=snap['content'])
        exp = args['expected']
        exact(exp, ('workspaceId', 'workspaceRevision', 'selectionEpoch', 'projectId', 'projectRevision'))
        integer(exp['workspaceRevision'], 0); integer(exp['selectionEpoch'], 0)
        if exp['workspaceId'] is not None: uid(exp['workspaceId'])
        if exp['projectId'] is not None: uid(exp['projectId'])
        if exp['projectRevision'] is not None: integer(exp['projectRevision'])
        wanted = expected(w, p if op in ('save', 'update', 'propose') else None)
        if exp != wanted:
            raise DraftError('STALE', **summary(w))
        if op in ('update', 'save', 'propose'):
            need(p is not None, 'NOT_SELECTED')
        if op in ('update', 'propose'):
            content(args['content'])
            if op == 'propose':
                return dict(ok=True, **receipt(w, p), candidateDigest=digest(args['content']),
                            summary=changes(p['working']['content'], args['content']))
        if w is None:
            w = dict(kind='kmad-draft-workspace', schemaVersion=1, workspaceId=str(uuid.uuid4()),
                     revision=1, selectionEpoch=0, selectedProjectId=None, projects=[])
        if op == 'new':
            text(args['name'], 200); need(len(w['projects']) < 16, 'SIZE_LIMIT', 'Project上限16。別の空保存場所を選べます。')
            identity = str(uuid.uuid4()); need(all(x['id'] != identity for x in w['projects']))
            c = dict(schemaVersion=1, name=args['name'], context={k: '' for k in CONTEXT},
                     capabilities=[], processes=[], sources=[], cells=[])
            p = dict(id=identity, working=dict(revision=1, content=c), saved=None)
            w['projects'].append(p)
        elif op == 'open':
            uid(args['projectId'])
            p = next((x for x in w['projects'] if x['id'] == args['projectId']), None)
            need(p is not None, 'NOT_FOUND')
        elif op == 'update':
            p['working'] = dict(revision=p['working']['revision']+1, content=copy.deepcopy(args['content']))
        elif op == 'save':
            p['saved'] = copy.deepcopy(p['working'])
        if op in ('new', 'open'):
            w['selectedProjectId'] = p['id']; w['selectionEpoch'] += 1
        w['revision'] += 1
        self._publish(w, old, cancelled)
        return dict(ok=True, **receipt(w, p), **({'content': p['working']['content']} if op == 'new' else {}))
