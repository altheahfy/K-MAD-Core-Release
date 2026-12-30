"""Ordinary UTF-8 work files in the native-selected Target. No governed effects.

Windows directory handles retain the namespace; replacements compare and write
through one exclusive handle. A failed in-place write is UNKNOWN, never atomic.
"""
from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes as w
import hashlib
import os
from pathlib import Path
import time
import uuid

from . import draft_store as ds
from .plan_governance import digest
from .project_source_scan import relative, checked, identity, read_handle, document_scope
from .project_target_binding import resolve, snapshot, root_identity

MAX_FILE = 4 * 1024 * 1024
RESERVED = ('.kmad-reviews', '.kmad-d0-recovery')


def file_relative(value):
    p=relative(value)
    ds.need(len(p.parts)<=64 and all(not os.path.isreserved(part) for part in p.parts),'FILE_SCOPE_DENIED')
    return p


def schemas():
    from .draft_protocol import obj, UUID, S
    h = dict(type='string',pattern='^[0-9a-f]{64}$')
    token = obj(dict(documentId=UUID,projectId=UUID,mode=dict(const='explicit'),
        revision=dict(type='integer',minimum=1),digest=h,rootIdentity=obj(dict(volumeId=S,fileId=S))))
    common = dict(scope=token,area=dict(enum=['target','review']),path=dict(type='string',minLength=1,maxLength=1024))
    bounds = dict(offset=dict(type='integer',minimum=0),maxBytes=dict(type='integer',minimum=4,maximum=256*1024))
    reads=[];writes=[]
    def variant(action, extra, optional=()):
        props=dict(common,action=dict(const=action),**extra)
        descriptions=dict(scope='Copy list.targetCode.fileScope; exact authorized Target binding, not a path.',
            area='target: selected root; review: own reviewer report area. Existing role/permission applies.',
            path='Relative to area, 1..1024 code points; dot=root. No absolute/parent/reserved/reparse paths.',
            action='list: directory; read: UTF-8 file; search: text; recovery: prior write; create: new file; replace: compare and overwrite; mkdir: directory.',
            limit='List items, default 100; follow cursor even for empty pages.',cursor='Copy returned cursor unchanged; digest pins listing/search.',
            offset='UTF-8 byte offset, default 0; follow nextOffset.',maxBytes='UTF-8 bytes per page, default 65536; maximum 262144.',
            sha256='Copy first read hash for subsequent pages; mismatch is stale.',query='Literal search text, 1..1024 code points.',
            operationId='Caller UUID; unknown effects: recover same operation, do not create a new id.',
            parents='mkdir only; default false. True creates missing parent directories.',
            content='UTF-8 body; maximum 4 MiB encoded bytes as well as character limit.',
            expectedSha256='replace: exact prior Target read hash; never substitute current hash automatically.')
        props={k:dict(v,description=descriptions[k]) for k,v in props.items()}
        return obj(props,[k for k in props if k not in optional])
    reads.append(variant('list',dict(limit=dict(type='integer',minimum=1,maximum=200),cursor=obj(dict(digest=h,position=dict(type='integer',minimum=0)))),('limit','cursor')))
    reads.append(variant('read',dict(**bounds,sha256=h),(*bounds,'sha256')))
    search_cursor=obj(dict(digest=h,pending=dict(type='array',maxItems=2000,items=dict(type='string',maxLength=1024)),
        file=dict(anyOf=[dict(type='null'),obj(dict(path=S,sha256=h,offset=dict(type='integer',minimum=0)))])))
    reads.append(variant('search',dict(query=dict(type='string',minLength=1,maxLength=1024),cursor=search_cursor),('cursor',)))
    reads.append(variant('recovery',dict(operationId=UUID,**bounds),tuple(bounds)))
    for action in ('create','replace','mkdir'):
        fields=dict(operationId=UUID)
        if action=='mkdir': fields['parents']=dict(type='boolean')
        else: fields['content']=dict(type='string',maxLength=MAX_FILE)
        if action=='replace': fields['expectedSha256']=h
        writes.append(variant(action,fields,('parents',) if action=='mkdir' else ()))
    # Top-level vocabulary remains available to the existing auth/Remote wrapper.
    def union(rows):
        props={k:v for row in rows for k,v in row['properties'].items()}
        props['action']=dict(enum=[row['properties']['action']['const'] for row in rows])
        return dict(type='object',properties=props,required=[*common,'action'],oneOf=rows)
    return dict(target_read=union(reads),target_write=union(writes))


def validate(op, args):
    from .project_protocol import validate_shape
    validate_shape(args,schemas()[op])
    file_relative(args['path'])
    if 'operationId' in args:ds.uid(args['operationId'])
    if 'content' in args:ds.need(len(args['content'].encode('utf-8'))<=MAX_FILE,'SIZE_LIMIT')


@contextmanager
def ancestors(path):
    """Hold existing root-to-parent directories without delete sharing."""
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE]
    k.CreateFileW.restype=w.HANDLE;k.CloseHandle.argtypes=[w.HANDLE]
    held=[]
    try:
        for p in reversed([Path(path),*Path(path).parents]):
            checked(p,p)
            h=k.CreateFileW(str(p),0,3,None,3,0x02200000,None)
            if h==ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
            held.append((p,h,root_identity(p)))
        yield
        for p,_,ident in held:ds.need(root_identity(p)==ident,'FILE_SCOPE_STALE')
    finally:
        for _,h,_ in reversed(held):k.CloseHandle(h)


@contextmanager
def exclusive(path, root):
    import msvcrt
    from .project_runtime_paths import final_handle, normalized
    checked(path,root)
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE]
    k.CreateFileW.restype=w.HANDLE;k.CloseHandle.argtypes=[w.HANDLE]
    h=k.CreateFileW(str(path),0xc0000000,0,None,3,0x00200000,None)
    if h==ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
    try:fd=msvcrt.open_osfhandle(h,os.O_RDWR|os.O_BINARY)
    except BaseException:k.CloseHandle(h);raise
    with os.fdopen(fd,'r+b',buffering=0) as stream:
        st=os.fstat(fd)
        ds.need(st.st_nlink==1 and [st.st_dev,st.st_ino]==identity(path),'FILE_SCOPE_DENIED')
        ds.need(normalized(final_handle(msvcrt.get_osfhandle(fd)))==normalized(path),'FILE_SCOPE_DENIED')
        yield stream


def check_open_target(stream,path,root):
    import msvcrt
    from .project_runtime_paths import final_handle,normalized
    st=os.fstat(stream.fileno());checked(path,root)
    ds.need(st.st_nlink==1 and identity(path)==[st.st_dev,st.st_ino] and
        normalized(final_handle(msvcrt.get_osfhandle(stream.fileno())))==normalized(path),'FILE_WRITE_UNKNOWN')


class Files:
    def __init__(self,d,session,context):
        ds.need(context is not None,'ROLE_CONNECTION_REQUIRED')
        self.d=d;self.session=session;self.context=context
        self.root,self.token,metadata=resolve(d)
        ds.need(self.token['mode']=='explicit','TARGET_ROOT_NOT_EXPLICIT')
        self.access=snapshot(d)['fileAccess']
        from .project_participants import Registry
        self.scope=document_scope(d,session.path,Registry(session.path).root,self.root)
        if metadata:self.scope.paths.extend(Path(metadata[k]) for k in ('gitDir','commonDir'))

    def check_write_time(self):
        preview = getattr(getattr(self.session, 'runtime_paths', None), 'preview', None)
        if preview:
            preview.require_active()

    def path(self,area,name,write=False):
        ds.need(area in ('target','review'),'FILE_SCOPE_DENIED')
        rel=file_relative(name)
        ds.need(not any(x.casefold() in (*RESERVED,'.git') for x in rel.parts),'FILE_SCOPE_DENIED')
        ds.need(not any(x.casefold().endswith(('.kmad','.kmad.data','.kmad.lock')) for x in rel.parts),'FILE_SCOPE_DENIED')
        if area=='review':
            ds.need(self.context.role=='reviewer' and self.access['reviewerReports'],'ROLE_DENIED')
            root=self.root/RESERVED[0]/self.context.participant
        else:
            ds.need(self.context.role in ('strategy','author','reviewer'),'ROLE_DENIED')
            if write:
                ds.need(self.context.role in ('strategy','author') and self.access['targetAuthors'],'ROLE_DENIED')
                if getattr(getattr(self.d, 'runtime_paths', None), 'binding', None):
                    ds.need(rel.parts[0].casefold() not in ('governor-kmad', '.kmad-instance'), 'FILE_SCOPE_DENIED')
            root=self.root
        p=root/rel
        if area=='target':
            # Exclusion before opening, including not-yet-existing files.
            ds.need(not any(p==Path(x) or p.is_relative_to(Path(x)) for x in self.scope.paths),'FILE_SCOPE_DENIED')
            ds.need(not self.scope.reserved(p),'FILE_SCOPE_DENIED')
            if p.exists():ds.need(not self.scope.excluded(p),'FILE_SCOPE_DENIED')
        return p

    def reserved(self,name):
        p=self.root/name
        with ancestors(self.root):
            if not p.exists():ds.effect_started();p.mkdir()
            checked(p,self.root)
            with ancestors(p):
                if not (p/'.gitignore').exists():
                    # Recover interrupted mkdir only when no user content exists.
                    ds.need(not any(p.iterdir()),'RESERVED_PATH_CONFLICT')
                    ds.effect_started()
                    with (p/'.gitignore').open('xb') as stream:stream.write(b'*\n');stream.flush();os.fsync(stream.fileno())
                with read_handle(p/'.gitignore',self.root) as stream:
                    ds.need(stream.read(4)==b'*\n','RESERVED_PATH_CONFLICT')
        return p

    def review_root(self):
        base=self.reserved(RESERVED[0]);p=base/self.context.participant
        with ancestors(base):
            if not p.exists():ds.effect_started()
            p.mkdir(exist_ok=True);checked(p,self.root)

    def backup_directory(self,path):
        base=self.reserved(RESERVED[1])
        key=digest(dict(documentId=self.token['documentId'],scope=self.token,
                        participant=self.context.participant,path=str(path.relative_to(self.root)).casefold()))
        p=base/key
        with ancestors(base):p.mkdir(exist_ok=True);checked(p,self.root)
        return p

    def read(self,path):
        with ancestors(path.parent),read_handle(path,self.root) as stream:
            raw=stream.read(MAX_FILE+1)
        ds.need(len(raw)<=MAX_FILE,'SIZE_LIMIT');utf8(raw)
        return raw


def utf8(raw):
    try:text=raw.decode('utf-8')
    except UnicodeError:raise ds.DraftError('FILE_ENCODING_UNSUPPORTED') from None
    ds.need('\x00' not in text,'FILE_ENCODING_UNSUPPORTED')
    return text


def fragment(raw,args):
    sha=hashlib.sha256(raw).hexdigest()
    ds.need(args.get('sha256',sha)==sha,'FILE_STALE')
    offset=args.get('offset',0);limit=args.get('maxBytes',64*1024)
    ds.need(type(offset) is int and 0<=offset<=len(raw) and type(limit) is int and 4<=limit<=256*1024,'INVALID_INPUT')
    if offset<len(raw) and raw[offset]&0xc0==0x80:
        previous=offset;following=offset
        while previous>0 and raw[previous]&0xc0==0x80:previous-=1
        while following<len(raw) and raw[following]&0xc0==0x80:following+=1
        nearest=previous if offset-previous<=following-offset else following
        raise ds.DraftError('INVALID_INPUT','offset must be a UTF-8 character boundary.',
            previousValidOffset=previous,nextValidOffset=following,nearestValidOffset=nearest,sha256=sha)
    end=min(len(raw),offset+limit)
    while end<len(raw) and raw[end]&0xc0==0x80:end-=1
    return dict(text=raw[offset:end].decode('utf-8'),sha256=sha,totalBytes=len(raw),offset=offset,
                nextOffset=end if end<len(raw) else None,partial=end<len(raw),complete=end==len(raw))


def replace(files,path,args,cancelled=None):
    raw=args['content'].encode('utf-8');utf8(raw)
    with ancestors(path.parent),exclusive(path,files.root) as stream:
        before=stream.read(MAX_FILE+1);ds.need(len(before)<=MAX_FILE,'SIZE_LIMIT');utf8(before)
        ds.need(hashlib.sha256(before).hexdigest()==args['expectedSha256'],'FILE_STALE')
        ds.effect_started()
        backup=files.backup_directory(path)
        with ancestors(backup):
            existing=list(backup.iterdir());ds.need(len(existing)<=1,'RECOVERY_CONFLICT')
            saved=existing[0] if existing else backup/(args['operationId']+'.before')
            if existing:
                ds.uid(saved.stem);ds.need(saved.suffix=='.before','RECOVERY_CONFLICT')
                with read_handle(saved,files.root) as f:ds.need(len(f.read(MAX_FILE+1))<=MAX_FILE,'SIZE_LIMIT')
            else:
                with saved.open('xb') as f:f.write(before);f.flush();os.fsync(f.fileno())
            started=False
            try:
                check_open_target(stream,path,files.root)
                ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
                files.check_write_time()
                ds.effect_started()
                started=True;stream.seek(0);stream.write(raw);stream.truncate();stream.flush();os.fsync(stream.fileno())
                stream.seek(0);ds.need(stream.read(MAX_FILE+1)==raw,'FILE_WRITE_UNKNOWN')
                check_open_target(stream,path,files.root)
            except (OSError,ds.DraftError) as exc:
                if started:return dict(ok=False,error=dict(code='FILE_WRITE_UNKNOWN',message='Read the current file before any conditional recovery.'),recoveryOperationId=saved.stem)
                if not existing:
                    try:saved.unlink()
                    except OSError:pass
                    else:raise
                # Preserve an earlier unresolved preimage, or a failed cleanup,
                # and make it discoverable without claiming a target write.
                error=exc.payload()['error'] if isinstance(exc,ds.DraftError) else dict(code='FILE_UNAVAILABLE',message='Replacement did not start.')
                return dict(ok=False,error=error,recoveryOperationId=saved.stem,recoveryRetained=True)
            ds.effect_committed()
            retained=False
            try:saved.unlink()
            except OSError:retained=True
            return dict(ok=True,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),recoveryRetained=retained,
                        **({'recoveryOperationId':saved.stem} if retained else {}))


def operate(d,session,op,args,cancelled=None):
    validate(op,args);files=Files(d,session,session.connection)
    ds.need(args['scope']==files.token,'TARGET_ROOT_STALE')
    with ancestors(files.root):
        ds.need(root_identity(files.root)==files.token['rootIdentity'],'TARGET_ROOT_STALE')
        return _operate(files,op,args,cancelled)


def _operate(files,op,args,cancelled):
    write=op=='target_write';action=args['action'];path=files.path(args['area'],args['path'],write)
    ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
    if write:
        files.check_write_time()
        if args['area']=='review':files.review_root()
    if action=='read':return dict(ok=True,**fragment(files.read(path),args))
    if action=='recovery':
        # This lookup does not create the recovery directory.
        key=digest(dict(documentId=files.token['documentId'],scope=files.token,
            participant=files.context.participant,path=str(path.relative_to(files.root)).casefold()))
        p=files.root/RESERVED[1]/key/(args['operationId']+'.before')
        return dict(ok=True,**fragment(files.read(p),args),recoveryOperationId=args['operationId'],
                    notice='Earliest unresolved preimage. Read current target before conditional recovery.')
    if action=='replace':return replace(files,path,args,cancelled)
    if action=='create':
        raw=args['content'].encode('utf-8');utf8(raw)
        with ancestors(path.parent):
            ds.need(not path.exists(),'FILE_EXISTS')
            temp=path.parent/('.kmad-create-'+str(uuid.uuid4())+'.tmp')
            published=False
            try:
                ds.effect_started()
                with temp.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
                ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
                files.check_write_time()
                # Windows rename refuses an existing destination (unlike replace).
                ds.effect_started()
                os.rename(temp,path);published=True
                ds.need(files.read(path)==raw,'FILE_WRITE_UNKNOWN')
            except (OSError,ds.DraftError):
                if published:return dict(ok=False,error=dict(code='FILE_WRITE_UNKNOWN',message='Creation may have committed. Read the target before any further write.'))
                raise
            finally:
                if temp.exists():
                    try:temp.unlink()
                    except OSError:pass
        ds.effect_committed()
        return dict(ok=True,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
    if action=='mkdir':
        missing=[];p=path
        while not p.exists():missing.append(p);p=p.parent
        ds.need(args.get('parents',False) or len(missing)<=1,'PARENT_MISSING')
        ds.need(len(missing)<=32,'SIZE_LIMIT');created=[]
        try:
            for p in reversed(missing):
                ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
                with ancestors(p.parent):
                    files.check_write_time()
                    ds.effect_started()
                    p.mkdir();checked(p,files.root)
                created.append(p.relative_to(files.root).as_posix())
            checked(path,files.root);ds.need(path.is_dir(),'FILE_EXISTS')
            ds.effect_committed()
            return dict(ok=True,created=created,existing=[] if missing else [args['path']],remaining=[])
        except (OSError,ds.DraftError):
            return dict(ok=False,error=dict(code='DIRECTORY_PARTIAL',message='Some directories may have been created.'),created=created,
                        remaining=[p.relative_to(files.root).as_posix() for p in reversed(missing) if p.relative_to(files.root).as_posix() not in created])
    return browse(files,path,args,cancelled)


def browse(files,path,args,cancelled):
    checked(path,files.root);action=args['action'];start=time.monotonic();rows=[];unscanned=[]
    def allowed(p):
        try:
            name=p.relative_to(files.root/RESERVED[0]/files.context.participant if args['area']=='review' else files.root).as_posix()
            files.path(args['area'],name);checked(p,files.root);return True
        except (OSError,ds.DraftError):return False
    if action=='list':
        with ancestors(path):
            for i,p in enumerate(path.iterdir()):
                ds.need(i<2000,'DIRECTORY_LIMIT')
                if allowed(p):rows.append(dict(name=p.name,kind='directory' if p.is_dir() else 'file'))
        rows.sort(key=lambda r:r['name'].casefold());stamp=digest(rows)
        cursor=args.get('cursor');pos=0
        key=digest(dict(scope=files.token,area=args['area'],path=args['path'],listing=stamp))
        if cursor:ds.exact(cursor,('digest','position'));ds.need(cursor['digest']==key,'FILE_STALE');pos=cursor['position'];ds.integer(pos,0)
        count=args.get('limit',100);end=min(len(rows),pos+count)
        return dict(ok=True,entries=rows[pos:end],listingDigest=stamp,complete=end==len(rows),nextCursor=dict(digest=key,position=end) if end<len(rows) else None)
    query=args['query'];area_root=files.root/RESERVED[0]/files.context.participant if args['area']=='review' else files.root
    key=digest(dict(scope=files.token,path=args['path'],area=args['area'],query=query))
    cursor=args.get('cursor');resume=None
    if cursor:
        ds.exact(cursor,('digest','pending','file'));ds.need(cursor['digest']==key,'FILE_STALE')
        ds.need(type(cursor['pending']) is list and len(cursor['pending'])<=2000,'INVALID_INPUT')
        pending=[files.path(args['area'],name) for name in cursor['pending']];resume=cursor['file']
        ds.need(all(p.is_relative_to(path) for p in pending),'FILE_SCOPE_DENIED')
        if resume is not None:
            ds.exact(resume,('path','sha256','offset'));ds.integer(resume['offset'],0)
            ds.need(pending and pending[-1]==files.path(args['area'],resume['path']),'INVALID_INPUT')
    else:pending=[path]
    inventory=[];total=0;matches=[];next_file=None;skipped=[]
    while pending:
        if time.monotonic()-start>=5 or len(inventory)>=2000 or total>=32*1024*1024 or len(matches)>=100:break
        p=pending.pop();ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
        if not allowed(p):continue
        if p.is_dir():
            with ancestors(p):
                children=[]
                for child in p.iterdir():
                    ds.need(len(children)+len(pending)<2000,'DIRECTORY_LIMIT')
                    children.append(child)
            pending.extend(reversed(sorted(children,key=lambda x:x.name.casefold())));continue
        try:raw=files.read(p)
        except (OSError,ds.DraftError):
            if resume is not None:raise ds.DraftError('FILE_STALE') from None
            skipped.append(p.relative_to(area_root).as_posix());continue
        if total+len(raw)>32*1024*1024:pending.append(p);break
        total+=len(raw);name=p.relative_to(area_root).as_posix();sha=hashlib.sha256(raw).hexdigest();inventory.append(dict(path=name,sha256=sha))
        text=utf8(raw);offset=0
        if resume is not None:
            ds.need(resume['path']==name and resume['sha256']==sha,'FILE_STALE')
            ds.need(resume['offset']<=len(raw),'INVALID_INPUT')
            try:offset=len(raw[:resume['offset']].decode('utf-8'))
            except UnicodeError:raise ds.DraftError('UTF8_BOUNDARY') from None
            resume=None
        while offset<len(text):
            if len(matches)>=100 or time.monotonic()-start>=5:
                pending.append(p);next_file=dict(path=name,sha256=sha,offset=len(text[:offset].encode('utf-8')));break
            at=text.find(query,offset)
            if at<0:break
            row=dict(path=name,sha256=sha,byteOffset=len(text[:at].encode('utf-8')),line=text.count('\n',0,at)+1,
                column=at-text.rfind('\n',0,at),context=text[max(0,at-80):at+len(query)+80])
            if len(ds.encode(matches+[row]))>256*1024:
                pending.append(p);next_file=dict(path=name,sha256=sha,offset=len(text[:offset].encode('utf-8')));break
            matches.append(row);offset=at+len(query)
        if next_file is not None:break
    remaining=[p.relative_to(area_root).as_posix() for p in pending]
    return dict(ok=True,matches=matches,scanned=inventory,unscanned=[*skipped,*remaining],partial=bool(skipped or remaining),
        complete=not skipped and not remaining,nextCursor=dict(digest=key,pending=remaining,file=next_file or resume) if remaining else None)
