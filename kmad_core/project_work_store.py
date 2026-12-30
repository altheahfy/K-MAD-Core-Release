"""Immutable common records. The Project document is the only publication point."""
import copy
import hashlib
from . import draft_store as ds
from .project_document import check_effect_path, safe_path, publish, validate_document, holds_lock

LIMIT = 16*1024*1024
RECORD_HEADS = ('domainRefs', 'workHeads', 'subjectHeads', 'evaluationHeads', 'decisionRefs', 'messageHeads')


def sha(raw): return hashlib.sha256(raw).hexdigest()


class RecordUnavailable(ds.DraftError):
    """Only an identified record blob failed; never an index/identity failure."""
    def __init__(self, code, ref):
        super().__init__(code)
        self.ref = ref


class IntegrityError(ds.DraftError):
    """Preserve the public diagnostic while preventing display fallback."""
    pass


def unavailable(exc, path='/reference'):
    # Primary subjects, evaluations and decisions are not repairable evidence.
    if not isinstance(exc, RecordUnavailable) or exc.ref['kind'] in ('subject','evaluation','decision'):
        raise exc
    return dict(availability='unavailable', code=exc.code, path=path, ref=exc.ref)


class Store:
    def __init__(self, document, *, cache_resolved=False):
        self.d = document
        self.root = document.data / 'revision' / 'common'
        self.project = document.document['workspace']['selectedProjectId']
        self.manifest = self.load_manifest()
        self.records_written = 0
        self._resolved = {} if cache_resolved else None

    def path(self, part, name, create=False):
        if not create:
            # safe_path checks every ancestor of the record. Only directory
            # creation needs to walk and validate each prefix separately.
            return safe_path(self.root / part / name)
        root = self.d.data
        for folder in ('revision','common',*part.split('/')):
            if not root.exists():
                check_effect_path(root)
                ds.effect_started(); root.mkdir()
            ds.safe_root(root)
            root = root / folder
        if not root.exists():
            check_effect_path(root)
            ds.effect_started(); root.mkdir()
        ds.safe_root(root)
        return safe_path(root / name)

    def put(self, part, name, value):
        raw = ds.encode(value); ds.need(len(raw)<=LIMIT, 'SIZE_LIMIT')
        path = self.path(part,name,True)
        if path.exists(): ds.need(path.read_bytes()==raw, 'HASH_CONFLICT')
        else: publish(path,value,None,lambda v: ds.need(ds.encode(v)==raw,'HASH_CONFLICT'))
        return sha(raw)

    def blob(self, value):
        digest = ds.digest(value)
        self.put('blobs',digest,value)
        return digest

    def read(self, part, name, digest):
        from .project_revision import hexhash
        hexhash(digest)
        path = self.path(part,name)
        ds.need(path.exists(),'COMMON_CONTENT_MISSING')
        with path.open('rb') as stream:
            from .project_document import check_handle
            check_handle(path,stream); raw=stream.read(LIMIT+1)
        ds.need(sha(raw)==digest,'COMMON_CONTENT_CHANGED')
        return ds.decode(raw,LIMIT)

    def read_blob(self, digest): return self.read('blobs',digest,digest)

    def load_manifest(self):
        ref = self.d.document.get('commonStateRef')
        if ref is None:
            return dict(format=3,projectId=self.project,documentId=self.d.document['documentId'],revision=0,
                previousRef=None,domainRefs={},workHeads={},materialRefs=dict(indexRef=None,lookupRef=None),subjectHeads={},evaluationHeads={},
                decisionRefs={},messageHeads={},operationRef=None,operationIndexRef=None,migration=None)
        m = self.read('manifests',ref['digest']+'.json',ref['digest'])
        ds.exact(m,('format','projectId','documentId','revision','previousRef','domainRefs','workHeads','materialRefs',
            'subjectHeads','evaluationHeads','decisionRefs','messageHeads','operationRef','operationIndexRef','migration'))
        ds.need(type(m['format']) is int and m['format'] in (1,2,3) and m['format']==ref['format'] and type(m['revision']) is int and m['revision']>0,'INVALID_STATE')
        from .project_work_schema import REF
        from .project_protocol import validate_shape
        for name in RECORD_HEADS:
            ds.need(isinstance(m[name],dict),'INVALID_STATE')
            for value in m[name].values():validate_shape(value,REF)
        ds.need(isinstance(m['materialRefs'],dict),'INVALID_STATE')
        if m['operationIndexRef'] is not None:
            from .project_revision import hexhash
            hexhash(m['operationIndexRef'])
        ds.need(m['projectId']==self.project and m['documentId']==self.d.document['documentId'], 'IDENTITY_MISMATCH')
        return m

    def require_blob_directory(self):
        """Open preflight: check for the directory without resolving its records."""
        manifest = self.manifest
        materials = manifest['materialRefs']
        if set(materials) == {'indexRef', 'lookupRef'}:
            has_materials = any(ref is not None for ref in materials.values())
        else:
            has_materials = bool(materials)
        if has_materials or manifest['operationIndexRef'] is not None or any(manifest[name] for name in RECORD_HEADS):
            from .project_instance import present
            ds.need(present(self.root / 'blobs'), 'COMMON_BLOBS_MISSING')

    def index_get(self, root, key, depth=0):
        if root is None:return None
        ds.need(depth<=64,'INVALID_STATE')
        try:node=self.read_blob(root)
        except ds.DraftError as exc:
            raise IntegrityError(exc.code,exc.message,**exc.metadata) from exc
        if node['kind']=='leaf':return node['entries'].get(key)
        ds.need(node['kind']=='branch' and depth<64,'INVALID_STATE')
        return self.index_get(node['children'].get(key[depth]),key,depth+1)

    def index_put(self, root, key, value, depth=0, replace=False):
        ds.need(depth<=64,'INVALID_STATE')
        node=self.read_blob(root) if root else dict(kind='leaf',entries={})
        if node['kind']=='branch':
            digit=key[depth]
            node['children'][digit]=self.index_put(node['children'].get(digit),key,value,depth+1,replace)
        else:
            old=node['entries'].get(key)
            ds.need(replace or old is None or old==value,'OPERATION_CONFLICT')
            node['entries'][key]=value
            if len(node['entries'])>32:
                ds.need(depth<64,'HASH_CONFLICT')
                children={}
                for k,v in sorted(node['entries'].items()):
                    children[k[depth]]=self.index_put(children.get(k[depth]),k,v,depth+1)
                node=dict(kind='branch',children=children)
        node['count']=len(node['entries']) if node['kind']=='leaf' else sum(self.index_count(r) for r in node['children'].values())
        return self.blob(node)

    def index_count(self, root):
        if root is None:return 0
        node=self.read_blob(root)
        if 'count' in node:return node['count']
        return len(node['entries']) if node['kind']=='leaf' else sum(self.index_count(r) for r in node['children'].values())

    def operation_key(self, oid):return ds.digest(dict(projectId=self.project,operationId=oid))

    def operation(self, oid):
        key=self.operation_key(oid)
        digest=self.index_get(self.manifest['operationIndexRef'],key)
        if not digest and not (self.root/'operations'/key[:2]).exists():
            return dict(state='not-in-current-history',receipt=None)
        path=self.path('operations/'+key[:2],key+'.json')
        if digest:
            receipt=self.read('operations/'+key[:2],key+'.json',digest)
            return dict(state='committed',receipt=receipt)
        if path.exists():
            # An immutable candidate is not evidence of publication. Its time and
            # input identity allow a *validated* deterministic retry.
            with path.open('rb') as stream:
                from .project_document import check_handle
                check_handle(path,stream);raw=stream.read(LIMIT+1)
            return dict(state='unknown',receipt=ds.decode(raw,LIMIT))
        return dict(state='not-in-current-history',receipt=None)

    def ensure_indexes(self):
        refs=self.manifest['materialRefs']
        if set(refs)=={'indexRef','lookupRef'}:return
        # Read-only compatibility with the unapproved r1 layout; compact once
        # on the next publication, without changing any historical ref/body.
        self.manifest['materialRefs']=dict(indexRef=None,lookupRef=None)
        for row in refs.values():
            self.manifest['materialRefs']['indexRef']=self.index_put(self.manifest['materialRefs']['indexRef'],ds.digest(row['ref']),row['blob'])
        for ref in self.manifest['workHeads'].values():self.index_work(self.resolve(ref))

    def lookup(self, namespace, key):
        refs=self.manifest['materialRefs']
        if set(refs)!={'indexRef','lookupRef'}:return None
        digest=self.index_get(refs['lookupRef'],ds.digest(dict(namespace=namespace,key=key)))
        try:return self.read_blob(digest) if digest else None
        except ds.DraftError as exc:
            raise IntegrityError(exc.code,exc.message,**exc.metadata) from exc

    def remember(self, namespace, key, value):
        self.ensure_indexes();refs=self.manifest['materialRefs']
        refs['lookupRef']=self.index_put(refs['lookupRef'],ds.digest(dict(namespace=namespace,key=key)),self.blob(value),replace=True)

    def index_work(self, body, old=None):
        if body.get('sourceKey'):self.remember('work-source',body['sourceKey'],body['id'])
        stages={w.get('scope',{}).get('stage') for w in (body,old or {})}
        for stage in stages-{None}:
            ids=set(self.lookup('condition-work',stage) or [])
            ids.discard(body['id'])
            if body.get('scope',{}).get('stage')==stage and body.get('conditions'):ids.add(body['id'])
            self.remember('condition-work',stage,sorted(ids))

    def index_items(self, root, offset=0):
        if root is None:return
        node=self.read_blob(root)
        if node['kind']=='leaf':
            yield from sorted(node['entries'].items())[offset:]
        else:
            for _,child in sorted(node['children'].items()):
                count=self.index_count(child)
                if offset>=count:offset-=count;continue
                yield from self.index_items(child,offset);offset=0

    def records(self, offset=0, limit=None, *, display=False):
        from itertools import islice
        refs=self.manifest['materialRefs']
        if set(refs)!={'indexRef','lookupRef'}:
            yield from islice(refs.values(),offset,None if limit is None else offset+limit);return
        for key,blob in islice(self.index_items(refs['indexRef'],offset),limit):
            try:entry=self.read_blob(blob)
            except ds.DraftError as exc:
                if not display or exc.code not in ('COMMON_CONTENT_MISSING','COMMON_CONTENT_CHANGED'):raise
                # The index stores a Ref digest, not the Ref. Never invent identity.
                yield dict(ref=None,recordKey=key,availability='unavailable',code=exc.code,path='/record');continue
            ds.need(ds.digest(entry['ref'])==key,'REFERENCE_MISMATCH')
            yield dict(ref=entry['ref'],blob=blob)

    def record_count(self):
        refs=self.manifest['materialRefs']
        if set(refs)!={'indexRef','lookupRef'}:return len(refs)
        return self.index_count(refs['indexRef'])

    def record(self, kind, value, *, semantic=None):
        self.ensure_indexes();value=dict(value,projectId=self.project)
        digest=ds.digest(semantic if semantic is not None else value)
        ref=dict(kind=kind,id=value['id'],revision=value['revision'],digest=digest)
        blob=self.blob(dict(ref=ref,body=value,semantic=semantic))
        refs=self.manifest['materialRefs'];refs['indexRef']=self.index_put(refs['indexRef'],ds.digest(ref),blob)
        self.records_written+=1
        return ref

    def record_blob(self, ref):
        from .project_work_schema import REF
        from .project_protocol import validate_shape
        validate_shape(ref,REF);refs=self.manifest['materialRefs']
        if set(refs)=={'indexRef','lookupRef'}:blob=self.index_get(refs['indexRef'],ds.digest(ref))
        else:blob=(refs.get(ds.digest(ref)) or {}).get('blob')
        ds.need(blob is not None,'REFERENCE_NOT_FOUND')
        return blob

    def resolve(self, ref):
        key = ds.digest(ref) if self._resolved is not None else None
        if key is not None and key in self._resolved:
            return copy.deepcopy(self._resolved[key])
        try:
            blob=self.record_blob(ref)
        except ds.DraftError as exc:
            raise IntegrityError(exc.code, exc.message, **exc.metadata) from exc
        try:
            entry=self.read_blob(blob)
        except ds.DraftError as exc:
            if exc.code in ('COMMON_CONTENT_MISSING','COMMON_CONTENT_CHANGED'):
                raise RecordUnavailable(exc.code, ref) from exc
            raise
        try:
            ds.need(entry['ref']==ref and entry['body']['projectId']==self.project,'REFERENCE_MISMATCH')
            ds.need(ds.digest(entry['semantic'] if entry['semantic'] is not None else entry['body'])==ref['digest'],'REFERENCE_MISMATCH')
        except ds.DraftError as exc:
            raise IntegrityError(exc.code, exc.message, **exc.metadata) from exc
        if key is not None:
            self._resolved[key] = copy.deepcopy(entry['body'])
        return entry['body']

    def commit(self, operation_id, writer, input_digest, result, *, before_publish=lambda:None, document=None):
        ds.need(holds_lock(self.d.lockpath),'LOCK_CONTEXT_REQUIRED')
        key=self.operation_key(operation_id)
        receipt=dict(projectId=self.project,operationId=operation_id,writer=writer,inputDigest=input_digest,result=result,
            expected=dict(manifestRef=self.d.document.get('commonStateRef'),documentRevision=self.d.document['documentRevision']),
            createdAt=getattr(self,'transaction_time',None))
        receipt_hash=self.put('operations/'+key[:2],key+'.json',receipt)
        self.manifest['operationIndexRef']=self.index_put(self.manifest['operationIndexRef'],key,receipt_hash)
        self.manifest['operationRef']=dict(operationId=operation_id,digest=receipt_hash)
        self.manifest['previousRef']=self.d.document.get('commonStateRef')
        self.manifest['revision']+=1
        self.manifest['format']=3
        digest=ds.digest(self.manifest)
        self.put('manifests',digest+'.json',self.manifest)
        v=copy.deepcopy(document or self.d.document)
        v['commonStateRef']=dict(format=3,digest=digest);v['documentRevision']+=1
        publish(self.d.path,v,self.d._loaded_raw,validate_document,before_publish)
        self.d._load();ds.effect_committed()
        return result
