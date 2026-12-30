"""Bounded source acquisition. No target processes, configuration or shell.

Host-created observations only. A scan of current context is never immutable
clearance evidence. Windows is the supported execution platform.
"""
from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from functools import wraps
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import time
import tempfile
import shutil

from . import draft_store as ds
from .plan_governance import digest

MAX_FILES = 2000
MAX_FILE = 2 * 1024 * 1024
MAX_BYTES = 32 * 1024 * 1024
_effect = ContextVar('scan_effect', default=None)

LANGUAGES = ('python', 'javascript', 'typescript', 'tsx', 'json', 'yaml')


def input_schema():
    """The scanner owns both its published vocabulary and semantic checks."""
    from .draft_protocol import obj, nullable
    path=dict(type='string',minLength=1,maxLength=1024)
    return obj(dict(
        mode=dict(enum=['inventory','file','text','ast'],description='inventory: file list; file: one UTF-8 file; text: rg search; ast: syntax search.'),
        paths=dict(type='array',items=path,minItems=1,maxItems=30,description='Target-relative; file mode: one path. Dot=root. No drive/root/UNC/parent/NUL/wildcards/trailing dot or space.'),
        excludePrefixes=dict(type='array',items=path,maxItems=30,description='Same path rules. Omit=[] (exclude nothing); do not exclude selected file.'),
        query=dict(anyOf=[dict(type='string',minLength=1,maxLength=4096),dict(type='null')],description='text/ast: required, nonempty, <=4096 UTF-8 bytes, no NUL; inventory/file: null or omit. Not a shell command.'),
        language=dict(anyOf=[dict(enum=list(LANGUAGES)),dict(type='null')],description='ast requires one listed language. Other modes require null or omission.'),
        acIds=dict(type='array',items=dict(type='string',minLength=1,maxLength=256),maxItems=100,description='Caller AC ids; omit=[]. No inferred achievement.')),
        ['mode','paths'])


def normalized(payload):
    import copy
    result=copy.deepcopy(payload)
    if isinstance(result,dict):
        result.setdefault('excludePrefixes',[]);result.setdefault('acIds',[])
        if result.get('mode') in ('inventory','file'):result.setdefault('query',None)
        if result.get('mode') in ('inventory','file','text'):result.setdefault('language',None)
    return result


def input_issue(test,path,condition,expected,code='SCAN_QUERY_INVALID',**facts):
    if not test:
        from .project_plan_validation import PlanInputError
        error=PlanInputError(code,[dict(path=path,condition=condition,expected=expected,
            recovery=dict(kind='correct-input',operation='plan_source_scan',guide='recovery/invalid-input'),**facts)])
        error.validation_scope='first-failure'
        raise error


def relative(value):
    ds.need(type(value) is str and bool(value) and len(value) <= 1024, 'SCAN_SCOPE_DENIED')
    p = PureWindowsPath(value)
    ds.need(not p.drive and not p.root and ':' not in value and
            not any(c in value for c in '\x00*?') and
            all(x not in ('..',) and not x.endswith((' ', '.')) for x in p.parts),
            'SCAN_SCOPE_DENIED')
    return Path(*p.parts)


def validate(payload, *, input_diagnostics=False):
    # Only a fresh caller input may receive Scan correction advice. Stored
    # requests and filesystem/Git paths retain their enclosing owner's diagnosis.
    def check(test,path,condition,expected,code='SCAN_QUERY_INVALID',**facts):
        if input_diagnostics:
            input_issue(test,path,condition,expected,code,**facts)
        else:
            ds.need(test,code)
    payload=normalized(payload)
    check(type(payload) is dict and set(payload)=={'mode','paths','excludePrefixes','query','language','acIds'},
                '/payload','fields','mode/paths and mode-dependent query/language; excludePrefixes/acIds may be omitted')
    check(payload['mode'] in ('inventory', 'text', 'ast', 'file'),'/payload/mode','enum','inventory/file/text/ast')
    for key, limit in (('paths', 30), ('excludePrefixes', 30)):
        check(type(payload[key]) is list and len(payload[key]) <= limit,
                    '/payload/'+key,'item-count','at most 30 relative paths','SCAN_SCOPE_DENIED',limit=30,unit='items')
        for name in payload[key]:
            try:relative(name)
            except ds.DraftError:
                if not input_diagnostics:raise
                input_issue(False,'/payload/'+key,'relative-path',
                    'Nonempty Target-relative path, <=1024 code points; no drive/root/parent/NUL/wildcards/trailing dot or space','SCAN_SCOPE_DENIED')
    check(bool(payload['paths']),'/payload/paths','min-items','at least one Target-relative path','SCAN_SCOPE_DENIED',limit=1,unit='items')
    check(type(payload['acIds']) is list and len(payload['acIds']) <= 100 and
            all(type(v) is str and 0 < len(v) <= 256 for v in payload['acIds']),'/payload/acIds','ac-identifiers','at most 100 ids, each 1..256 code points')
    if payload['mode'] == 'file':
        check(len(payload['paths']) == 1, '/payload/paths','file-path-count',
                    'exactly one Target-relative file path for mode=file','SCAN_SCOPE_DENIED',
                    actualCount=len(payload['paths']),limit=1,unit='items')
    if payload['mode'] in ('inventory', 'file'):
        check(payload['query'] is None,'/payload/query','mode-null','inventory/file requires null or omission')
        check(payload['language'] is None,'/payload/language','mode-null','inventory/file requires null or omission')
    else:
        check(type(payload['query']) is str and 0 < len(payload['query'].encode('utf-8')) <= 4096
                and '\x00' not in payload['query'],'/payload/query','utf8-query','nonempty query, no NUL, at most 4096 UTF-8 bytes',limit=4096,unit='bytes')
        check(payload['language'] in LANGUAGES if payload['mode'] == 'ast' else
                payload['language'] is None,'/payload/language','mode-language','ast requires a supported language; text requires null or omission')


def identity(path):
    st = Path(path).stat(follow_symlinks=False)
    return [st.st_dev, st.st_ino]


def checked(path, root):
    path, root = Path(path), Path(root)
    ds.need(path.is_relative_to(root), 'SCAN_SCOPE_DENIED')
    # Check ancestors including root. Do not resolve a link then trust its target.
    for p in [path, *path.parents]:
        st = p.stat(follow_symlinks=False)
        if p.is_symlink() or getattr(st, 'st_file_attributes', 0) & 0x400:
            exc=ds.DraftError('SCAN_SCOPE_DENIED')
            if p.is_relative_to(root):exc.target_relative_path=p.relative_to(root).as_posix()
            raise exc
    if path.resolve() != path.absolute():
        exc=ds.DraftError('SCAN_SCOPE_DENIED');exc.target_relative_path=path.relative_to(root).as_posix()
        raise exc
    return path


@contextmanager
def read_handle(path, root):
    """Deny write/delete sharing; an active effect retains the duplicate through publish."""
    import ctypes
    from ctypes import wintypes as w
    import msvcrt
    ds.need(os.name == 'nt', 'SCAN_PLATFORM_UNSUPPORTED')
    checked(path, root)
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    k.CreateFileW.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    h = k.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    if h == ctypes.c_void_p(-1).value: raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)
    except Exception:
        k.CloseHandle(h)
        raise
    with os.fdopen(fd, 'rb') as f:
        st = os.fstat(f.fileno())
        ds.need(st.st_nlink == 1 and [st.st_dev, st.st_ino] == identity(path), 'SCAN_SCOPE_DENIED')
        from .project_runtime_paths import final_handle, normalized
        ds.need(normalized(final_handle(msvcrt.get_osfhandle(f.fileno()))) == normalized(path),
                'SCAN_SCOPE_DENIED')
        checked(path, root)
        guard=_effect.get()
        if guard is not None and str(path) not in guard['files']:
            retained=guard['handles'].enter_context(os.fdopen(os.dup(f.fileno()),'rb'))
            guard['files'][str(path)]=(Path(path),Path(root),retained,[(p,identity(p)) for p in [Path(path),*Path(path).parents]])
        yield f


class Scope:
    def __init__(self, document, session_path, registry_root, tool_root, scratch_root, code_root=None):
        self.root = Path(code_root or document.root).absolute()
        self.document = document.path.absolute()
        session_path=Path(session_path)
        self.paths = [document.path, document.lockpath, document.data, session_path, session_path.with_suffix('.lock'),
                      session_path.parent/'connection-observations.json',
                      Path(registry_root), Path(tool_root), Path(scratch_root)]
        paths = getattr(document, 'runtime_paths', None)
        if getattr(paths, 'preview', None):
            self.paths.extend([paths.preview.base, paths.preview.app_root])
        elif getattr(paths, 'binding', None):
            from .project_instance import base
            self.paths.extend([base(paths.home), self.root / '.kmad-instance'])
        # Session may not live above the entire Target: that would hide all source.
        ds.need(not any(self.root.is_relative_to(Path(p)) for p in self.paths), 'SCAN_SCOPE_DENIED')
        if getattr(paths, 'preview', None):
            from .project_location import preview_restricted
            preview_restricted(paths, self.root, target_root=True)
        self.excluded_ids = {tuple(identity(p)) for p in self.paths if Path(p).exists()}
        self.parent_id = identity(self.document.parent)
        self.managed_names=[self.document,session_path,session_path.parent/'connection-observations.json']

    def reserved(self, p):
        # No stat of the candidate: it may disappear during concurrent publish.
        for managed in self.managed_names:
            if (re.fullmatch(re.escape(managed.name)+r'\.[A-Za-z0-9_-]+\.tmp(?:\.prior)?',p.name)
                    and managed.parent.exists() and identity(p.parent)==identity(managed.parent)):
                return 'host-publication-candidate; retained candidate may indicate COMMIT_UNKNOWN'
        return None

    def excluded(self, p):
        rel = p.relative_to(self.root)
        if any(x.casefold() in ('.kmad-reviews','.kmad-d0-recovery') for x in rel.parts): return 'reserved-work-files'
        if '.git' in rel.parts: return 'git-metadata'
        if any(p == Path(x) or p.is_relative_to(Path(x)) for x in self.paths): return 'host-managed'
        if self.reserved(p): return self.reserved(p)
        if tuple(identity(p)) in self.excluded_ids: return 'host-managed-identity'
        return None

    def collect(self, payload, deadline, cancelled=None, *, cache=None):
        validate(payload)
        files, excluded, skipped, seen = {}, [], [], set()
        total = 0
        prefixes = [self.root / relative(v) for v in payload['excludePrefixes']]
        def tick():
            ds.need(cancelled is None or not cancelled.is_set(), 'CANCELLED')
            ds.need(time.monotonic() < deadline, 'SCAN_LIMIT')
        def visit(p, direct=False):
            nonlocal total
            tick()
            reason = self.reserved(p)
            if not reason:
                ds.need(p.exists(), 'SCAN_UNAVAILABLE')
                reason = self.excluded(p)
            if reason:
                ds.need(not direct, 'SCAN_SCOPE_DENIED')
                excluded.append(dict(path=p.relative_to(self.root).as_posix(), reason=reason)); return
            if any(p == x or p.is_relative_to(x) for x in prefixes):
                ds.need(payload['mode'] != 'file', 'SCAN_SCOPE_DENIED')
                excluded.append(dict(path=p.relative_to(self.root).as_posix(), reason='requested-prefix')); return
            checked(p, self.root)
            key = os.path.normcase(str(p))
            if key in seen: return
            seen.add(key)
            if p.is_dir():
                ds.need(payload['mode'] != 'file', 'SCAN_SCOPE_DENIED')
                for child in sorted(p.iterdir(), key=lambda x: x.name.casefold()): visit(child)
                return
            ds.need(p.is_file(), 'SCAN_SCOPE_DENIED')
            name = p.relative_to(self.root).as_posix()
            ds.need(len(files) + len(skipped) < MAX_FILES, 'SCAN_LIMIT')
            with read_handle(p, self.root) as stream:
                before=os.fstat(stream.fileno())
                stamp=(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)
                cache_key=('scan-refresh-file',str(self.document),str(p),stamp)
                cached=cache.get(cache_key) if cache is not None else None
                raw=cached if cached is not None else stream.read(MAX_FILE + 1)
                after=os.fstat(stream.fileno())
                ds.need(stamp==(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),'SCAN_CONTEXT_CHANGED')
                if cache is not None and cached is None and len(raw)<=MAX_FILE and cache.get('scan-bytes',0)+len(raw)<=MAX_BYTES:
                    cache[cache_key]=raw;cache['scan-bytes']=cache.get('scan-bytes',0)+len(raw)
            ds.need(len(raw) <= MAX_FILE and total + len(raw) <= MAX_BYTES, 'SCAN_LIMIT')
            total += len(raw)
            try:
                raw.decode('utf-8')
                ds.need(b'\x00' not in raw, 'SCAN_ENCODING_UNSUPPORTED')
            except (UnicodeError, ds.DraftError):
                ds.need(payload['mode'] != 'file', 'SCAN_ENCODING_UNSUPPORTED')
                skipped.append(dict(path=name, reason='non-UTF8-or-binary', digest=hashlib.sha256(raw).hexdigest())); return
            files[name] = dict(raw=raw, identity=identity(p), digest=hashlib.sha256(raw).hexdigest())
        for name in payload['paths']: visit(self.root / relative(name), direct=True)
        inventory = [dict(path=k, identity=v['identity'], digest=v['digest']) for k,v in sorted(files.items())]
        return dict(request=payload,files=files, inventory=inventory, excluded=excluded, skipped=skipped,
                    scopeFingerprint=digest(dict(inventory=inventory, skipped=skipped)), bytes=total,
                    rootIdentity=identity(self.root))


def compare_raw(blob, worktree):
    """Display classification only; never used to grant freshness."""
    if blob == worktree: return 'identical'
    if b'\x00' not in blob + worktree and blob.replace(b'\r\n', b'\n') == worktree.replace(b'\r\n', b'\n'):
        return 'eol-only'
    return 'raw-different'


def scan_storage(paths=None):
    if getattr(paths, 'preview', None):
        return paths.install / '.source-scan-tools/lock.json', paths.root / 'source-scan/scratch'
    lock = Path(__file__).parent.parent / '.source-scan-tools/lock.json'
    return lock, lock.parent / 'scratch'


def document_scope(document, session_path, registry_root, code_root, *, paths=None):
    lock, scratch = scan_storage(paths or getattr(document, 'runtime_paths', None))
    return Scope(document, session_path, registry_root, lock.parent, scratch, code_root=code_root)


class Tools:
    def __init__(self, lock_path=None, *, paths=None):
        self.paths = paths if getattr(paths, 'preview', None) else None
        default_lock, scratch = scan_storage(self.paths)
        self.lock_path = Path(lock_path) if lock_path else default_lock
        self.scratch = self.lock_path.parent / 'scratch' if lock_path else scratch
        ds.need(self.lock_path.is_file(), 'SCAN_TOOL_UNAVAILABLE')
        if self.paths:
            from .project_instance import read
            self.entries = read(self.paths, self.lock_path)
        else:
            self.entries = json.loads(self.lock_path.read_text(encoding='utf-8'))
        ds.need(self.entries.get('version') == 1, 'SCAN_TOOL_UNAVAILABLE')

    def get(self, name):
        from .project_source_scan_process import verified_tool
        entry = self.entries['tools'][name]
        if self.paths:
            entry = self.paths.preview.scan_tool(self.paths, entry, name)
        if name=='git' and os.name=='nt':
            # Git for Windows cmd/bin git.exe are launchers, not the pinned engine.
            p=Path(entry['path'])
            ds.need(p.parent.name.lower()=='bin' and p.parent.parent.name.lower() in ('mingw64','mingw32'),
                    'SCAN_TOOL_UNAVAILABLE')
        return verified_tool(entry), entry


def query_snapshot(scope, payload, tools, deadline, cancelled=None):
    """Capture once, release source handles, invoke one OSS on copies only."""
    from .project_source_scan_process import run
    from .project_source_scan_git import context
    before=scope.collect(payload,deadline,cancelled)
    before['context']=context(scope,before,tools,deadline,cancelled)
    if payload['mode']=='file':
        ds.need(len(before['files'])==1 and not before['skipped'], 'SCAN_UNAVAILABLE')
        rows=[dict(path=name, encoding='utf-8', bytes=len(item['raw']),
                   sha256=item['digest'], text=item['raw'].decode('utf-8'))
              for name,item in before['files'].items()]
        return before, dict(files=rows, matches=[], tool=None, complete=True)
    if payload['mode']=='inventory':
        return before, dict(matches=[], tool=None, complete=not before['skipped'])
    name='rg' if payload['mode']=='text' else 'ast-grep'
    if tools.paths:
        tools.paths.preview.require_active()
    exe,entry=tools.get(name)
    scratch = tools.scratch
    if tools.paths:
        tools.paths.preview.directory(tools.paths, scratch)
    else:
        scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='kmad-source-scan-',dir=scratch) as temp:
        root=Path(temp);snapshot=root/'snapshot';snapshot.mkdir()
        if tools.paths:
            tools.paths.check_path(root)
            tools.paths.check_path(snapshot)
        for relative_name,item in before['files'].items():
            target=snapshot/relative_name;target.parent.mkdir(parents=True,exist_ok=True)
            if tools.paths:
                tools.paths.check_path(target.parent)
                with target.open('xb') as stream:
                    tools.paths.check_path(target, stream)
                    stream.write(item['raw'])
            else:
                target.write_bytes(item['raw'])
            checked(target,snapshot)
            ds.need(target.stat().st_nlink==1 and hashlib.sha256(target.read_bytes()).hexdigest()==item['digest'],
                    'SCAN_CONTEXT_CHANGED')
        config=root/'safe.yml'
        if tools.paths:
            with config.open('xb') as stream:
                tools.paths.check_path(config, stream)
                stream.write(b'ruleDirs: []\n')
        else:
            config.write_bytes(b'ruleDirs: []\n')
        if tools.paths:
            tools.paths.preview.require_active()
        if name=='rg':
            argv=['--no-config','--no-ignore','--hidden','--json','--color','never','-e',payload['query'],str(snapshot)]
        else:
            argv=['run','--config',str(config),'--lang',payload['language'],'--pattern',payload['query'],'--json=compact']
            for ignore in ('hidden','dot','vcs','parent','global','exclude'):argv+=['--no-ignore',ignore]
            argv.append(str(snapshot))
        code,out,err=run(exe,argv,root,deadline,cancelled)
        ds.need(code in (0,1),'SCAN_QUERY_INVALID')
        matches=[]
        if name=='rg':
            records=[json.loads(line) for line in out.splitlines() if line]
            for record in records:
                if record.get('type')!='match':continue
                data=record['data'];matches.append(dict(path=data['path'].get('text'),line=data['line_number'],
                                                        excerpt=data['lines'].get('text'),spans=data['submatches']))
        else:
            for record in json.loads(out or b'[]'):
                matches.append(dict(path=record['file'],line=record['range']['start']['line']+1,
                                    excerpt=record['text'],range=record['range']))
        for row in matches:
            ds.need(type(row['path']) is str,'SCAN_UNAVAILABLE')
            p=Path(row['path']);p=p if p.is_absolute() else root/p
            ds.need(p.is_relative_to(snapshot),'SCAN_SCOPE_DENIED')
            rel=p.relative_to(snapshot).as_posix();ds.need(rel in before['files'],'SCAN_SCOPE_DENIED')
            row['path']=rel
        after=scope.collect(payload,deadline,cancelled)
        after['context']=context(scope,after,tools,deadline,cancelled)
        ds.need(before['context']==after['context'],'SCAN_CONTEXT_CHANGED')
        ds.need(before['scopeFingerprint']==after['scopeFingerprint'] and before['rootIdentity']==after['rootIdentity'],
                'SCAN_CONTEXT_CHANGED')
        return before,dict(matches=matches,tool=dict(id=name,version=entry['version'],exeSha256=entry['sha256'],
                          configDigest=hashlib.sha256(config.read_bytes()).hexdigest(),query=payload['query']),
                          complete=not before['skipped'],exitCode=code,stderr=err.decode('utf-8',errors='replace'))


def execute(session, args, cancelled=None):
    """Two short publication sections; no Project/auth locks while OSS runs."""
    from .project_document import locked
    from .project_participants import Registry
    from .project_protocol import validate as validate_operation
    from .project_adoption import inspect
    from . import project_execution as plan, project_lineage as lineage, project_revision as rev
    registry=Registry(session.path)
    validate_operation('plan_source_scan',args);validate(args['payload'])
    ds.need(session.connection is not None,'ROLE_CONNECTION_REQUIRED')
    ds.uid(args['operationId'])
    def capture():
        writer=registry.verify(session.connection,'plan_source_scan')
        state,_=session.load();d=session.document(state)
        return writer,state,d
    def preflight(writer,state,d):
        d._load();session.check(state,d);ds.need(inspect(d)=='adopted','NOT_ADOPTED')
        current=plan.state(d);e=session.expected(state,d)
        fingerprint=digest(dict(operation='plan_source_scan',payload=args['payload'],writer=writer))
        prior=current['operations'].get(args['operationId'])
        if prior:
            ds.need(prior['inputDigest']==fingerprint and prior['writer']==lineage.key(writer),'OPERATION_CONFLICT')
            ds.effect_committed()
            return current,e,fingerprint,dict(ok=True,mode='adopted',expected=e,
                    executionData=dict(replayed=True,resultRef=prior['resultRef']))
        ds.need(args['expected']==plan.expected(d,e,current,session.connection),'STALE')
        plan.authority(d)
        return current,e,fingerprint,None
    deadline=time.monotonic()+30
    with registry.lock(),locked(session.lockpath):
        writer,state,d=capture()
        with d._locked():
            current,e,fingerprint,replay=preflight(writer,state,d)
            if replay:return replay
            tools=Tools(paths=getattr(session, 'runtime_paths', None))
            subject=plan.authority(d);ident=plan.identity(d)
    from .project_target_binding import resolve
    code_root,binding,metadata=resolve(d)
    scope=document_scope(d,session.path,registry.root,code_root)
    scope.binding_metadata=metadata
    scope.explicit_binding=binding['mode']=='explicit'
    before,result=query_snapshot(scope,args['payload'],tools,deadline,cancelled)
    # The source handles were closed before OSS; no stale lock ownership crosses phases.
    with registry.lock(),locked(session.lockpath):
        started=time.monotonic();writer,state,d=capture()
        with d._locked():
            current,e,fingerprint,replay=preflight(writer,state,d)
            if replay:return replay
            ds.need(plan.identity(d)==ident and plan.authority(d)==subject,'STALE')
            ds.need(resolve(d)[1]==binding,'EVIDENCE_STALE')
            ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
            after=scope.collect(args['payload'],min(deadline,started+2),cancelled)
            ds.need(before['scopeFingerprint']==after['scopeFingerprint'] and
                    before['rootIdentity']==after['rootIdentity'],'SCAN_CONTEXT_CHANGED')
            from .project_source_scan_git import context
            latest=context(scope,after,tools,min(deadline,started+2),cancelled)
            ds.need(latest==before['context'],'SCAN_CONTEXT_CHANGED')
            obs=dict(provenance='host',method='bounded-source-scan/v2',scope=str(scope.root),
                     source=str(d.path),publicationVintage=latest.get('head') or latest['kind'],observedAt=rev.now(),
                     availability='available' if result['complete'] else 'unknown',
                     claim='Host tool output on the recorded bytes; no semantic or completeness verdict',
                     limitations='Scope-limited; no hostile same-user OS isolation; raw EOL difference is not git status',
                     acIds=args['payload']['acIds'],classification='observation',
                     files=[dict(path=str(scope.root/row['path']),digest=row['digest']) for row in before['inventory']],
                     scan=dict(version=3,binding=binding,request=args['payload'],target=latest,result=result,
                               coverage=dict(inventory=before['inventory'],excluded=before['excluded'],
                                             skipped=before['skipped'],scopeFingerprint=before['scopeFingerprint']),
                               hostPaths=dict(session=str(session.path),registry=str(registry.root),
                                              tools=str(tools.lock_path),scratch=str(tools.scratch))))
            from .project_content_identity import scan_identity
            obs['scan']['contentIdentity']=scan_identity(obs['scan'])
            obs['scan']['contentDigest']=digest(obs['scan']['contentIdentity'])
            ds.need(time.monotonic()<min(deadline,started+2),'SCAN_LIMIT')
            current['lineage']=lineage.merge(current['lineage'],lineage.current(d))
            ref=plan.save_blob(d,current,'observation',obs,writer,subject)
            current['operations'][args['operationId']]=dict(inputDigest=fingerprint,writer=lineage.key(writer),resultRef=ref)
            plan.publish_state(d,current,cancelled)
            return dict(ok=True,mode='adopted',expected=session.expected(state,d),
                        executionData=dict(replayed=False,resultRef=ref,
                         planExpected=plan.expected(d,session.expected(state,d),current,session.connection)))


def refresh(observation, deadline=None, document=None, *, cache=None):
    """Validate current canonical binding before touching recorded Target paths."""
    from .project_document import ProjectDocument, holds_lock, locked
    from .project_target_binding import resolve
    from .project_source_scan_git import context
    from .project_content_identity import scan_identity,current_scope
    scan=observation['scan'];expected=scan_identity(scan)
    ds.need(observation['availability']=='available','EVIDENCE_UNAVAILABLE')
    if scan['version']==3:
        ds.need(expected==scan['contentIdentity'] and digest(expected)==scan['contentDigest'],'EVIDENCE_CONTENT_UNVERIFIED')
    if document is None:
        document=ProjectDocument(observation['source'])
        ds.need(not holds_lock(document.lockpath),'LOCK_CONTEXT_REQUIRED')
        with document._locked():
            document._load();return refresh(observation,deadline,document,cache=cache)
    ds.need(holds_lock(document.lockpath),'LOCK_CONTEXT_REQUIRED');document.reuse_loaded()
    root,binding,metadata=resolve(document)
    guard=_effect.get()
    if guard is not None:guard['observations'][digest(observation)]=(observation,document)
    scope=current_scope(document,root)
    if metadata:scope.paths.extend(Path(metadata[k]) for k in ('gitDir','commonDir'))
    deadline=deadline or time.monotonic()+2
    before=identity(root);actual=scope.collect(scan['request'],deadline,cache=cache)
    current=scan_identity(dict(version=3,request=scan['request'],coverage=actual))
    ds.need(current==expected,'EVIDENCE_CONTENT_CHANGED','証拠の対象ファイル名または内容が変わりました。現在の成果物を再提出してください。')
    ds.need(before==identity(root) and resolve(document)[1]==binding,'TARGET_ROOT_STALE')
    return digest(current)



def effect_guard(fn):
    @wraps(fn)
    def guarded(*args, **kwargs):
        if _effect.get() is not None:return fn(*args,**kwargs)
        with ExitStack() as handles:
            token=_effect.set(dict(handles=handles,observations={},files={}))
            try:return fn(*args,**kwargs)
            finally:_effect.reset(token)
    return guarded


def before_effect_publish():
    guard=_effect.get()
    if guard:
        deadline=time.monotonic()+2
        for obs,document in list(guard['observations'].values()):refresh(obs,deadline,document)
        from .project_runtime_paths import final_handle, normalized
        import msvcrt
        for path,root,stream,ancestors in guard['files'].values():
            checked(path,root)
            ds.need(all(identity(p)==original for p,original in ancestors),'EVIDENCE_STALE')
            st=os.fstat(stream.fileno())
            ds.need(st.st_nlink==1 and [st.st_dev,st.st_ino]==identity(path),'EVIDENCE_STALE')
            ds.need(normalized(final_handle(msvcrt.get_osfhandle(stream.fileno())))==normalized(path),'EVIDENCE_STALE')
