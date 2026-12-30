"""One Project-owned code scope. Native setting and read-only projections."""
import copy
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import time
import uuid

from . import draft_store as ds
from .plan_governance import digest


def validate(value):
    try:
        ds.need(type(value) is dict)
        ds.exact(value, ('version', 'revision', 'selection') + (('fileAccess',) if value.get('version') in (2,3) else ()) + (('confirmedLocation','confirmationSource') if value.get('version')==3 else ()))
        ds.need(type(value['version']) is int and value['version'] in (1, 2, 3))
        if value['version'] in (2,3):
            ds.exact(value['fileAccess'], ('targetAuthors','reviewerReports'))
            ds.need(all(type(x) is bool for x in value['fileAccess'].values()))
        ds.need(type(value['revision']) is int and value['revision'] > 0)
        def ident(v):
            ds.exact(v, ('volumeId', 'fileId'))
            for k in v: ds.need(type(v[k]) is str and 0 < len(v[k]) <= 128)
        def path(v):
            ds.need(type(v) is str and Path(v).is_absolute() and len(v) <= 32760)
            ds.need(not v.startswith(('\\\\', '//')) and str(Path(v).absolute()) == v)
        if value['version']==3:
            ds.exact(value['confirmedLocation'],('documentPath','parentIdentity'))
            path(value['confirmedLocation']['documentPath']);ident(value['confirmedLocation']['parentIdentity'])
            ds.need(value['confirmationSource'] in ('native','legacy-compatible'))
        s = value['selection']
        if s is not None:
            ds.exact(s, ('rootPath', 'rootIdentity', 'gitMetadata'))
            path(s['rootPath']); ident(s['rootIdentity'])
            m = s['gitMetadata']
            if m is not None:
                ds.exact(m, ('gitDir', 'gitDirIdentity', 'commonDir', 'commonDirIdentity'))
                for k in ('gitDir', 'commonDir'): path(m[k]); ident(m[k + 'Identity'])
    except (ds.DraftError, ValueError, TypeError, KeyError):
        raise ds.DraftError('TARGET_BINDING_INVALID', 'Invalid target binding; preserve the Project and use verified recovery') from None


def root_identity(path):
    """Target roots and their Git metadata must remain on fixed drives."""
    return directory_identity(path, (3,), 'TARGET_ROOT_UNAVAILABLE')


def drive_type(path):
    fn = ctypes.WinDLL('kernel32', use_last_error=True).GetDriveTypeW
    fn.argtypes = [w.LPCWSTR]
    fn.restype = w.UINT
    return fn(Path(path).anchor)


def directory_identity(path, drive_types, error):
    """Read the identity of a local directory without following reparse points."""
    from .project_source_scan import checked
    from .project_runtime_paths import final_handle, normalized
    p = Path(path)
    ds.need(os.name == 'nt' and p.is_absolute() and not str(p).startswith('\\\\'), error)
    ds.need(drive_type(p) in drive_types, error)
    checked(p, p)
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.argtypes = [w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE]
    k.CreateFileW.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    class Info(ctypes.Structure):
        _fields_ = [('attributes',w.DWORD),('created',w.FILETIME),('accessed',w.FILETIME),
                    ('written',w.FILETIME),('volume',w.DWORD),('sizeHi',w.DWORD),
                    ('sizeLo',w.DWORD),('links',w.DWORD),('indexHi',w.DWORD),('indexLo',w.DWORD)]
    k.GetFileInformationByHandle.argtypes = [w.HANDLE, ctypes.POINTER(Info)]
    h = k.CreateFileW(str(p), 0, 7, None, 3, 0x02200000, None)
    if h == ctypes.c_void_p(-1).value: raise ctypes.WinError(ctypes.get_last_error())
    try:
        i = Info()
        ds.need(k.GetFileInformationByHandle(h, ctypes.byref(i)) and i.attributes & 0x10
                and not i.attributes & 0x400 and normalized(final_handle(h)) == normalized(p), error)
        return dict(volumeId=str(i.volume), fileId=str((i.indexHi << 32) | i.indexLo))
    finally: k.CloseHandle(h)


def location(d):
    from .project_location import project_directory_identity
    return dict(documentPath=str(d.path.resolve()), parentIdentity=project_directory_identity(d.path.parent))


def confirmation_required(d,value):
    if value is not None and value['selection'] is None:return False
    if value and value['version']==3:return value['confirmedLocation']!=location(d)
    ref=d.document.get('adoptionRef')
    return bool(ref and ref['documentPath']!=str(d.path.resolve()))


def upgrade_location(d):
    # Only the existing same-location/root selection can be upgraded implicitly.
    from .project_document import publish,validate_document
    value=d.document.get('targetCodeBinding')
    if not value or value['version']==3 or confirmation_required(d,value):return
    s=snapshot(d)
    if probe(s)['state'] not in ('current','unset'):return
    old=d.path.read_bytes();updated=copy.deepcopy(d.document)
    updated['targetCodeBinding']=dict(value,version=3,fileAccess=value.get('fileAccess',dict(targetAuthors=False,reviewerReports=False)),confirmedLocation=location(d),confirmationSource='legacy-compatible')
    updated['documentRevision']+=1
    publish(d.path,updated,old,validate_document);d.document=updated


def snapshot(d):
    value = d.document.get('targetCodeBinding')
    if value is not None: validate(value)
    mode = 'legacy-parent' if value is None else 'unset' if value['selection'] is None else 'explicit'
    selection = value['selection'] if value else None
    return dict(confirmationRequired=confirmation_required(d,value),documentId=d.document['documentId'], projectId=d.document['workspace']['selectedProjectId'],
                binding=dict(mode=mode, revision=value['revision'] if value else 0,
                             digest=digest(value) if value else None),
                root=None if mode == 'unset' else dict(path=selection['rootPath'] if selection else str(d.root),
                      identity=copy.deepcopy(selection['rootIdentity']) if selection else None),
                metadata=copy.deepcopy(selection['gitMetadata']) if selection else None,
                fileAccess=copy.deepcopy(value.get('fileAccess', dict(targetAuthors=False,reviewerReports=False))) if value else dict(targetAuthors=False,reviewerReports=False))


def probe(s):
    if s.get('confirmationRequired'):return dict(state='confirmation-required',reason='LOCATION_TARGET_CONFIRMATION_REQUIRED')
    if s['root'] is None: return dict(state='unset', reason='TARGET_ROOT_UNSET')
    start = time.monotonic()
    try:
        ident = root_identity(s['root']['path'])
        if time.monotonic() - start > .25: return dict(state='unknown', reason='TARGET_CHECK_TIMEOUT')
        if s['root']['identity'] is not None and ident != s['root']['identity']:
            return dict(state='identity-mismatch', reason='TARGET_ROOT_STALE')
        return dict(state='current', reason='LEGACY_PARENT_NOT_EXPLICIT' if s['binding']['mode']=='legacy-parent' else None)
    except (OSError, ds.DraftError): return dict(state='unavailable', reason='TARGET_ROOT_UNAVAILABLE')


def projection(s, check, role, adopted):
    allowed = role in ('author', 'reviewer')
    reason = 'ROLE_DENIED' if not allowed else 'NOT_ADOPTED' if not adopted else 'TARGET_ROOT_UNSET' if s['root'] is None else None
    if reason is None and check['state'] in ('unavailable', 'identity-mismatch','confirmation-required'): reason = check['reason']
    result = dict(version=1, **{k:copy.deepcopy(s[k]) for k in ('documentId','projectId','binding','root')},
                scope=dict(relativeTo='code-root',access='read-only',pathsOutsideRoot=False),
                currentness=check, scan=dict(roleAllowed=allowed,available=False if reason else None,reason=reason or 'NOT_PROBED'))
    result['fileAccess'] = copy.deepcopy(s['fileAccess'])
    result['fileScope'] = dict(documentId=s['documentId'],projectId=s['projectId'],**s['binding'],rootIdentity=s['root']['identity']) if s['binding']['mode']=='explicit' and not s.get('confirmationRequired') else None
    return result


def prepare_read(session):
    from contextlib import nullcontext
    from .project_document import locked
    from .project_participants import Registry
    registry=Registry(session.path)
    with registry.lock() if session.connection else nullcontext():
        if session.connection: registry.verify(session.connection,'list')
        with locked(session.lockpath):
            state,_=session.load()
            if state['documentPath'] is None: return None
            d=session.document(state)
            with d._locked():
                d._load();session.check(state,d);s=snapshot(d)
                route=(state['sessionId'],state['routingEpoch'])
    # No registry/session/document lock can cross this boundary.
    check = probe(s)
    if (check['state'] == 'current' and s['binding']['mode'] == 'explicit'
            and getattr(getattr(d, 'runtime_paths', None), 'binding', None)):
        from .project_instance import check_target
        try:
            check_target(d, s['root']['path'], expected=s['metadata'])
        except (OSError, ValueError):
            check = dict(state='unavailable', reason='TARGET_ROOT_UNAVAILABLE')
    return s,route,check


def read_projection(session,state,d,prepared):
    s=snapshot(d)
    check=dict(state='unknown',reason='TARGET_CHANGED_DURING_READ')
    if prepared and prepared[0]==s and prepared[1]==(state['sessionId'],state['routingEpoch']): check=prepared[2]
    return projection(s,check,session.connection.role if session.connection else 'operator',d.document['adoptionRef'] is not None)


def resolve(d):
    s = snapshot(d)
    ds.need(not s['confirmationRequired'],'LOCATION_TARGET_CONFIRMATION_REQUIRED','Projectの保存場所が変わりました。既存の開発対象フォルダ設定で一度確認してください。')
    ds.need(s['root'] is not None, 'TARGET_ROOT_UNSET')
    from .project_instance import check_target
    if getattr(getattr(d, 'runtime_paths', None), 'binding', None):
        ds.need(s['binding']['mode'] == 'explicit', 'TARGET_ROOT_NOT_EXPLICIT')
    try:
        ident = root_identity(s['root']['path'])
        check_target(d, s['root']['path'], expected=s['metadata'])
    except OSError: raise ds.DraftError('TARGET_ROOT_UNAVAILABLE') from None
    ds.need(s['root']['identity'] is None or ident == s['root']['identity'], 'TARGET_ROOT_STALE')
    token = dict(documentId=s['documentId'],projectId=s['projectId'],**s['binding'],rootIdentity=ident)
    if token['mode']=='legacy-parent': token['digest']=digest(dict(**token,root=s['root']['path']))
    return Path(s['root']['path']), token, s['metadata']


def candidate(d, path, session_path):
    if path is None: return None
    from .project_participants import Registry
    from .project_source_scan import document_scope
    from .project_source_scan_git import metadata
    from .project_instance import check_target
    root = Path(path).absolute()
    check_target(d, root)
    ident = root_identity(root)
    document_scope(d,session_path,Registry(session_path).root,root)
    m = metadata(root,None,time.monotonic()+5)
    if m:
        ds.need(not any(root.is_relative_to(Path(m[k])) for k in ('gitDir','commonDir')),'SCAN_SCOPE_DENIED')
    return dict(rootPath=str(root),rootIdentity=ident,gitMetadata=m)


def native(host, op, args):
    from .project_document import locked, publish, validate_document
    session=host.session
    if op=='target-root-abort':
        ds.exact(args,()); host.target_pending=None; return dict(ok=True)
    if op=='target-root-preview':
        ds.need(type(args) is dict and {'expected','path'} <= set(args) <= {'expected','path','fileAccess'}); host.target_pending=None
        access=copy.deepcopy(args.get('fileAccess',dict(targetAuthors=False,reviewerReports=False)))
        ds.exact(access,('targetAuthors','reviewerReports'));ds.need(all(type(x) is bool for x in access.values()))
        with locked(session.lockpath):
            s,_=session.load();d=session.document(s)
            with d._locked():
                d._load();session.check(s,d);e=session.expected(s,d);ds.need(e==args['expected'],'STALE')
                name=d.document['workspace']['projects'][0]['working']['content']['name']
        choice=candidate(d,args['path'],session.path)
        p=dict(previewRef=str(uuid.uuid4()),expected=e,selection=choice,projectName=name,fileAccess=access)
        host.target_pending=(copy.deepcopy(p),time.monotonic()+120)
        return dict(ok=True,preview=p)
    ds.need(type(args) is dict and {'expected','previewRef'}<=set(args)<={'expected','previewRef','fileAccess'})
    pending=getattr(host,'target_pending',None);host.target_pending=None
    ds.need(pending is not None,'REVIEW_STALE');p,until=pending
    ds.need(time.monotonic()<until and args['expected']==p['expected'] and args['previewRef']==p['previewRef'],'REVIEW_STALE')
    access=copy.deepcopy(args.get('fileAccess',p['fileAccess']))
    ds.exact(access,('targetAuthors','reviewerReports'));ds.need(all(type(x) is bool for x in access.values()))
    with locked(session.lockpath):
        s,_=session.load();d=session.document(s)
        with d._locked():
            d._load();session.check(s,d);ds.need(session.expected(s,d)==p['expected'],'STALE')
    choice=candidate(d,p['selection']['rootPath'] if p['selection'] else None,session.path)
    ds.need(choice==p['selection'],'TARGET_ROOT_STALE')
    with locked(session.lockpath):
        s,_=session.load();d=session.document(s)
        with d._locked():
            _,raw=d._load();session.check(s,d);ds.need(session.expected(s,d)==p['expected'],'STALE')
            def recheck():
                if choice:
                    from .project_instance import check_target
                    check_target(d, choice['rootPath'], expected=choice['gitMetadata'])
                    ds.need(root_identity(choice['rootPath'])==choice['rootIdentity'],'TARGET_ROOT_STALE')
                    if choice['gitMetadata']:
                        for key in ('gitDir','commonDir'):
                            ds.need(root_identity(choice['gitMetadata'][key])==choice['gitMetadata'][key+'Identity'],'TARGET_ROOT_STALE')
            recheck();value=copy.deepcopy(d.document)
            value['targetCodeBinding']=dict(version=3,confirmedLocation=location(d),confirmationSource='native',revision=value.get('targetCodeBinding',{}).get('revision',0)+1,selection=choice,fileAccess=access if choice else dict(targetAuthors=False,reviewerReports=False))
            value['documentRevision']+=1
            publish(d.path,value,raw,validate_document,recheck);d._load()
            ds.need(d.document==value,'COMMIT_UNKNOWN')
    return dict(ok=True)
