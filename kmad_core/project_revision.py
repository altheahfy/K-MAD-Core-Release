"""Project revision snapshots. The .kmad replace is the only current commit.
Callers use the document lock, including v1 writers; history is immutable.
"""
import copy
import hashlib
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from . import draft_store as ds
from .project_document import ProjectDocument, check_effect_path, holds_lock, publish, safe_path, validate_document
from .assessments import AssessmentCollection, CellRecord, DefinitionReview

LIMIT = 16*1024*1024
COMPONENT = 'kmad.project-definition.v1'

def now(): return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def sha(raw): return hashlib.sha256(raw).hexdigest()
def key(c): return c['capabilityId']+'×'+c['processId']
def hexhash(v): ds.need(type(v) is str and len(v)==64 and all(c in '0123456789abcdef' for c in v))
def integer(v, minimum=0): ds.need(type(v) is int and minimum<=v<=ds.MAX_INT)
def uid(v):
    try: ds.need(type(v) is str and str(uuid.UUID(v))==v and uuid.UUID(v).version in (4,5))
    except (ValueError,AttributeError): raise ds.DraftError('INVALID_INPUT') from None

def read(p,limit=LIMIT):
    with safe_path(p).open('rb') as f: raw=f.read(limit+1)
    return ds.decode(raw,limit),raw

@contextmanager
def guard(d):
    if holds_lock(d.lockpath): yield
    else:
        with d._locked(): yield

def document_for(root,instance_id,adapter):
    from .instance import load_instance_record, validate_instance_binding
    root=Path(root)
    if not (root/'instance.json').exists(): return None
    record=load_instance_record(root)
    if record['components']['definitionAdapter']!=COMPONENT: return None
    validate_instance_binding(record,instance_id,definition_adapter=adapter)
    source=safe_path(adapter.path if adapter is not None else root.parent/'definition.json')
    ds.need(source.name=='definition.json' and source.parent.name.endswith('.kmad.data'),'IDENTITY_MISMATCH')
    d=ProjectDocument(Path(str(source.parent)[:-5]),writable=True)
    d._load()
    ref=d.document['adoptionRef']
    ds.need(ref and ref['instanceId']==instance_id and record['definitionSource']==str(Path(ref['documentPath']+'.data')/'definition.json'),'IDENTITY_MISMATCH')
    if root.resolve()!=(d.data/'state').resolve():
        ds.need(root.parent.resolve()==d.data.resolve() and root.name.startswith('pending-') and
                holds_lock(d.lockpath) and not (d.data/'state').exists(),'IDENTITY_MISMATCH')
        ds.uid(root.name[8:]); return None
    return d

def source_definition(source):
    from .project_adapter import validate_source
    from .definitions import Definition,Element,Process,Cell,validate_shape,DefinitionShapeError
    validate_source(source); c=source['content']
    v=Definition(ds.digest(source),tuple(Element(x['id'],x['name']) for x in c['capabilities']),
        tuple(Process(x['id'],x['name']) for x in c['processes']),
        tuple(Cell(key(x),x['capabilityId'],x['processId'],x['meaning'],dict(x)) for x in c['cells'] if x['applies']=='YES'))
    try:validate_shape(v)
    except DefinitionShapeError as exc:raise ds.DraftError('INVALID_DEFINITION',str(exc)) from exc
    return v

def state_ref(s): return dict(sha256=ds.digest(s),stateRevision=s['stateRevision'])
def validate_ref(r):
    ds.exact(r,('sha256','stateRevision'));hexhash(r['sha256']);integer(r['stateRevision'])

def validate_state(v):
    from .validation import is_utc_timestamp
    ds.exact(v,('kind','schemaVersion','documentId','projectId','instanceId','documentPath','stateRevision',
                'definitionRevision','source','assessments','cellIdentities','retiredAxisIds','previous','initialRef','transition') + (('decisions',) if v.get('schemaVersion') == 2 else ()))
    ds.need(v['kind']=='kmad-project-revision-state');ds.need(type(v['schemaVersion']) is int and v['schemaVersion'] in (1,2))
    ds.uid(v['documentId']);ds.uid(v['projectId']);integer(v['stateRevision']);integer(v['definitionRevision'],1)
    ds.need(v['instanceId']=='project-'+v['documentId']);ds.need(type(v['documentPath']) is str and Path(v['documentPath']).is_absolute())
    source=v['source'];definition=source_definition(source)
    ds.need(all(source[k]==v[k] for k in ('documentId','projectId','documentPath')),'IDENTITY_MISMATCH')
    if source['schemaVersion']==2: ds.need(source['definitionRevision']==v['definitionRevision'])
    a=v['assessments'];ds.exact(a,('schemaVersion','boundDefinitionDigest','bindingRevision','lastDefinitionReview','cells'))
    for cell in a['cells'].values(): ds.exact(cell,('status','gap','reason','revision','updatedAt','actor'))
    if a['lastDefinitionReview'] is not None:ds.exact(a['lastDefinitionReview'],('fromDigest','toDigest','actor','updatedAt','reason'))
    collection=AssessmentCollection.from_dict(a);collection.validate()
    ds.need(collection.bound_definition_digest==definition.definition_digest)
    cells={key(c):c for c in source['content']['cells']}
    ds.need(set(collection.cells)=={k for k,c in cells.items() if c['applies']=='YES'})
    ds.need(type(v['cellIdentities']) is dict and set(v['cellIdentities'])==set(cells))
    ids=set()
    for k,item in v['cellIdentities'].items():
        ds.exact(item,('id','semanticRevision','activationId'));uid(item['id']);integer(item['semanticRevision'],1)
        ds.need(item['id'] not in ids);ids.add(item['id'])
        if cells[k]['applies']=='YES': uid(item['activationId'])
        else: ds.need(item['activationId'] is None)
    ds.exact(v['retiredAxisIds'],('capabilities','processes'))
    for axis,values in v['retiredAxisIds'].items():
        ds.need(type(values) is list and len(set(values))==len(values))
        for x in values: ds.axis_id(x)
        ds.need(not set(values)&{x['id'] for x in source['content'][axis]})
    for r in (v['previous'],v['initialRef']):
        if r is not None:validate_ref(r)
    t=v['transition'];baseline=t.get('kind')=='baseline'
    ds.exact(t,('kind','at','actor','proposal','reviewSet','approval','mapping')+(('legacyDocumentRevision',) if baseline else ()))
    ds.need(t['kind'] in ('baseline','definition-revision','assessment-write','assessment-batch','outcome-establish','outcome-replace','outcome-reaffirm','outcome-cancel'))
    if v['schemaVersion']==1:ds.need(t['kind'] in ('baseline','definition-revision','assessment-write'))
    ds.need(is_utc_timestamp(t['at']));ds.text(t['actor'])
    if baseline:
        integer(t['legacyDocumentRevision'],1)
        ds.need(v['stateRevision']==0 and v['definitionRevision']==1 and v['previous'] is None and v['initialRef'] is None and source['schemaVersion']==1)
    else:
        ds.need(v['stateRevision']>0 and v['previous'] is not None and v['previous']['stateRevision']==v['stateRevision']-1)
        ds.need(v['initialRef'] is not None and v['initialRef']['stateRevision']==0)
    if t['kind']!='definition-revision':
        ds.need(t['proposal'] is None and t['reviewSet'] is None and t['approval'] is None and t['mapping']==[])
    else:
        validate_proposal_ref(t['proposal']);ds.need(type(t['reviewSet']) is list and bool(t['reviewSet']))
        for r in t['reviewSet']:hexhash(r)
        ds.exact(t['approval'],('at','actor','confirmedReviewer','confirmedContributors','requestDigest','reviewSetDigest','previewDigest'))
        ds.need(is_utc_timestamp(t['approval']['at']));ds.text(t['approval']['actor']);ds.text(t['approval']['confirmedReviewer'])
        ds.need(type(t['approval']['confirmedContributors']) is list)
        for x in t['approval']['confirmedContributors']:ds.text(x)
        for k in ('requestDigest','reviewSetDigest','previewDigest'):hexhash(t['approval'][k])
        ds.need(type(t['mapping']) is list)
    if v['schemaVersion']==2:
        from .project_decisions import validate_decisions
        validate_decisions(v)
    ds.need(len(ds.encode(v))<=LIMIT,'SIZE_LIMIT')

def legacy(d):
    from .project_adapter import validate_source
    source,_=read(d.data/'definition.json',3*1024*1024);validate_source(source)
    ref=d.document['adoptionRef'];ds.need(ref is not None,'IDENTITY_MISMATCH')
    ds.need(source['documentId']==d.document['documentId'] and source['projectId']==d.document['workspace']['selectedProjectId'] and source['documentPath']==ref['documentPath'],'IDENTITY_MISMATCH')
    return source

def current(d):
    from .instance import verify_instance
    from .project_adapter import ProjectDefinitionAdapter
    d._load();source=legacy(d);ref=d.document['adoptionRef']
    adapter=ProjectDefinitionAdapter(d.data/'definition.json',source['projectId'])
    for name in ('instance.json','instance-established.json'):safe_path(d.data/'state'/name)
    verify_instance(d.data/'state',ref['instanceId'],definition_adapter=adapter)
    if d.document['schemaVersion'] in (2,3):
        ds.need(ds.digest(source)==ref['definitionDigest'],'SOURCE_STALE')
        s=d.document['revisionState'];validate_state(s)
        initial=load_history(d,s['initialRef'])
        ds.need(initial['source']==source and initial['transition']['kind']=='baseline','IDENTITY_MISMATCH')
        return copy.deepcopy(s)
    ds.need(ds.digest(source)==ref['definitionDigest'],'SOURCE_STALE')
    a,_=read(d.data/'state/assessments.json')
    ds.need(a['boundDefinitionDigest']==ds.digest(source),'SOURCE_STALE')
    namespace=uuid.UUID(d.document['documentId'])
    cells={key(c):dict(id=str(uuid.uuid5(namespace,key(c))),semanticRevision=1,
            activationId=str(uuid.uuid5(namespace,'active:'+key(c))) if c['applies']=='YES' else None) for c in source['content']['cells']}
    s=dict(kind='kmad-project-revision-state',schemaVersion=1,documentId=d.document['documentId'],projectId=source['projectId'],
        instanceId=ref['instanceId'],documentPath=source['documentPath'],stateRevision=0,definitionRevision=1,source=source,assessments=a,
        cellIdentities=cells,retiredAxisIds=dict(capabilities=[],processes=[]),previous=None,initialRef=None,
        transition=dict(kind='baseline',at=source['acceptedAt'],actor=source['acceptedBy'],proposal=None,reviewSet=None,approval=None,mapping=[],legacyDocumentRevision=d.document['documentRevision']))
    validate_state(s);return s

def adapter_source(adapter):
    source=adapter.legacy_source()
    ds.need(adapter.path.name=='definition.json' and adapter.path.parent.name.endswith('.kmad.data'),'IDENTITY_MISMATCH')
    d=ProjectDocument(Path(str(adapter.path.parent)[:-5]))
    ds.need(adapter.path.resolve()==(d.data/'definition.json').resolve(),'IDENTITY_MISMATCH')
    with guard(d):
        d._load()
        ds.need(d.document['documentId']==source['documentId'],'IDENTITY_MISMATCH')
        if d.document['schemaVersion'] in (2,3):return current(d)['source']
        return source

def revision_root(d,create=False):
    r=d.data/'revision'
    if create:
        check_effect_path(r)
        r.mkdir(exist_ok=True)
    if not r.exists():return r
    ds.safe_root(r)
    for p in r.iterdir():
        if p.name in ('history','evidence'):ds.safe_root(p)
        elif p.name in ('proposal.json','decisions-proposals.json') or p.name.endswith(('.tmp','.prior')):safe_path(p)
        else:raise ds.DraftError('REVISION_INPUT_UNAVAILABLE','Unknown revision root entry')
    return r

def immutable(d,folder,value):
    ds.effect_started()  # revision directories / immutable evidence precede receipt
    r=revision_root(d,True)/folder
    check_effect_path(r)
    r.mkdir(exist_ok=True);ds.safe_root(r)
    raw=ds.encode(value);ds.need(len(raw)<=LIMIT,'SIZE_LIMIT');digest=sha(raw);p=safe_path(r/(digest+'.json'))
    if p.exists():ds.need(p.read_bytes()==raw,'HASH_CONFLICT')
    else:publish(p,value,None,lambda v:ds.need(ds.encode(v)==raw))
    ds.need(p.read_bytes()==raw,'COMMIT_UNKNOWN');return digest

def load_blob(d,folder,digest,*,cache=None):
    hexhash(digest);r=d.data/'revision';ds.safe_root(r);ds.safe_root(r/folder)
    path=r/folder/(digest+'.json')
    def stamp():
        safe_path(path);s=path.stat()
        parents=tuple((str(p),p.stat().st_dev,p.stat().st_ino) for p in path.parents)
        return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,parents)
    try:
        before=stamp() if cache is not None else None
        key=('immutable-blob',str(d.path),d.document['documentRevision'],folder,digest,before)
        if cache is not None and key in cache:return copy.deepcopy(cache[key])
        v,raw=read(path)
        if cache is not None:ds.need(before==stamp(),'REVISION_INPUT_UNAVAILABLE')
    except FileNotFoundError:raise ds.DraftError('HISTORY_UNAVAILABLE' if folder=='history' else 'REVISION_INPUT_UNAVAILABLE') from None
    ds.need(sha(raw)==digest,'HASH_MISMATCH')
    if cache is not None and len(cache)<4096 and cache.get('immutable-blob-bytes',0)+len(raw)<=8*1024*1024:
        cache[key]=copy.deepcopy(v);cache['immutable-blob-bytes']=cache.get('immutable-blob-bytes',0)+len(raw)
    return v

def load_history(d,ref):
    validate_ref(ref);s=load_blob(d,'history',ref['sha256']);validate_state(s)
    ds.need(s['stateRevision']==ref['stateRevision'] and s['documentId']==d.document['documentId'] and s['documentPath']==d.document['adoptionRef']['documentPath'],'IDENTITY_MISMATCH');return s

def base(s):return dict(documentId=s['documentId'],projectId=s['projectId'],instanceId=s['instanceId'],definitionDigest=ds.digest(s['source']),bindingRevision=s['assessments']['bindingRevision'],stateRevision=s['stateRevision'],stateDigest=ds.digest(s))
def validate_proposal_ref(r):
    ds.exact(r,('id','revision','digest'));ds.uid(r['id']);integer(r['revision'],1);hexhash(r['digest'])
def proposal_ref(c):return dict(id=c['proposalId'],revision=c['revision'],digest=c['savedRef']) if c else None

def is_adopted(s,c):
    if not c:return False
    if s['transition']['proposal']==proposal_ref(c):return True
    # Assessment writes retain the existing DefinitionReview record. Its reason
    # binds the adopted proposal digest, so no historical-chain scan is needed.
    review=s['assessments']['lastDefinitionReview']
    return bool(review and review['reason']=='Independent reviewed Matrix revision '+c['savedRef']
                and review['toDigest']==ds.digest(s['source']))

def validate_control(c):
    ds.exact(c,('kind','schemaVersion','controlRevision','proposalId','revision','base','savedRef','status','reviewRefs','operations'))
    ds.need(c['kind']=='kmad-project-revision-proposal');ds.version(c['schemaVersion']);integer(c['controlRevision'],1)
    ds.exact(c['base'],('documentId','projectId','instanceId','definitionDigest','bindingRevision','stateRevision','stateDigest'))
    ds.uid(c['base']['documentId']);ds.uid(c['base']['projectId']);ds.need(c['base']['instanceId']=='project-'+c['base']['documentId'])
    for field in ('definitionDigest','stateDigest'):hexhash(c['base'][field])
    for field in ('bindingRevision','stateRevision'):integer(c['base'][field])
    validate_proposal_ref(proposal_ref(c));ds.need(c['status'] in ('saved','withdrawn'));ds.need(type(c['reviewRefs']) is list and len(set(c['reviewRefs']))==len(c['reviewRefs']))
    for r in c['reviewRefs']:hexhash(r)
    ds.need(type(c['operations']) is list)
    for o in c['operations']:
        ds.exact(o,('operationId','inputDigest','resultRef'));ds.uid(o['operationId']);hexhash(o['inputDigest']);hexhash(o['resultRef'])
    ds.need(len(ds.encode(c))<=LIMIT,'SIZE_LIMIT')

def control(d):
    r=revision_root(d);p=r/'proposal.json'
    if not p.exists():return None,None
    try:c,raw=read(p);validate_control(c);return c,raw
    except (ValueError,TypeError,KeyError):raise ds.DraftError('REVISION_INPUT_UNAVAILABLE') from None

def cell_reference(s,k,state_hash=None):
    if k not in s['cellIdentities']:return None
    a=s['assessments']['cells'].get(k);i=s['cellIdentities'][k]
    return dict(projectId=s['projectId'],documentId=s['documentId'],stateHash=state_hash,definitionId='definition-'+s['documentId'],definitionRevision=s['definitionRevision'],definitionDigest=ds.digest(s['source']),cellId=i['id'],key=k,semanticRevision=i['semanticRevision'],activationId=i['activationId'],assessmentRevision=a['revision'] if a else None)

def change_refs(old,new):
    refs=[]
    for axis in ('capabilities','processes','sources'):
        a={x['id']:x for x in old[axis]};b={x['id']:x for x in new[axis]}
        refs += [axis+':'+k for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)]
    a={key(x):x for x in old['cells']};b={key(x):x for x in new['cells']}
    refs += ['cell:'+k for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)]
    refs += ['context:'+k for k in old['context'] if old['context'][k]!=new['context'][k]]
    if old['name']!=new['name']:refs.append('name')
    return refs

def mapping(s,content,intent,proposal_id):
    """Complete old/new grid; conservative reset for any changed dependency."""
    ds.content(content);old=s['source']['content'];oldc={key(x):x for x in old['cells']};newc={key(x):x for x in content['cells']}
    ds.need(type(intent) is list and len(intent)==len(oldc.keys()|newc.keys()),'MAPPING_INCOMPLETE')
    rows={}
    for r in intent:
        ds.exact(r,('key','reason','predecessors','contextUnchanged'));ds.text(r['reason']);ds.need(type(r['contextUnchanged']) is bool and type(r['predecessors']) is list)
        ds.need(r['key'] not in rows);rows[r['key']]=r
        for prior in r['predecessors']:ds.need(prior in oldc,'INVALID_PREDECESSOR')
    ds.need(set(rows)==oldc.keys()|newc.keys(),'MAPPING_INCOMPLETE')
    for axis in ('capabilities','processes'):ds.need(not set(s['retiredAxisIds'][axis])&{x['id'] for x in content[axis]},'RETIRED_ID')
    def axes(c,axis):return {x['id']:{k:v for k,v in x.items() if k!='name'} for x in c[axis]}
    osrc={x['id']:x for x in old['sources']};nsrc={x['id']:x for x in content['sources']}
    output=[];identities={}
    namespace=uuid.UUID(proposal_id)
    for k in sorted(rows):
        a=oldc.get(k);b=newc.get(k);r=rows[k];same=a is not None and b is not None
        semantic=same and {x:v for x,v in a.items() if x!='applies'}=={x:v for x,v in b.items() if x!='applies'}
        if same:
            for axis,idkey in (('capabilities','capabilityId'),('processes','processId')):
                semantic=semantic and axes(old,axis).get(a[idkey])==axes(content,axis).get(b[idkey])
            semantic=semantic and all(osrc.get(x)==nsrc.get(x) for x in set(a['sourceIds'])|set(b['sourceIds']))
            semantic=semantic and (old['context']==content['context'] or r['contextUnchanged'])
        action='none'
        if b:
            prior=s['cellIdentities'].get(k)
            identities[k]=dict(id=prior['id'] if prior else str(uuid.uuid5(namespace,k)),semanticRevision=(prior['semanticRevision']+(not semantic)) if prior else 1,
                activationId=(prior['activationId'] if same and a['applies']=='YES' else str(uuid.uuid5(namespace,'active:'+k))) if b['applies']=='YES' else None)
            if b['applies']=='YES':action='retain' if same and a['applies']=='YES' and semantic else 'reset'
            elif a and a['applies']=='YES':action='retire'
        elif a and a['applies']=='YES':action='retire'
        output.append(dict(key=k,oldRef=cell_reference(s,k,ds.digest(s)),newRef=None,predecessors=r['predecessors'],reason=r['reason'],assessmentAction=action))
    return output,identities

def build(s,p,at,actor,approval=None,reviews=None):
    m,ids=mapping(s,p['content'],p['mappingIntent'],p['proposalId'])
    v=copy.deepcopy(s);v.update(stateRevision=s['stateRevision']+1,definitionRevision=s['definitionRevision']+1,source=p['source'],cellIdentities=ids,previous=state_ref(s),initialRef=s['initialRef'] or state_ref(s))
    a=AssessmentCollection.from_dict(s['assessments']);cells={}
    for row in m:
        if row['assessmentAction']=='retain':cells[row['key']]=a.cells[row['key']]
        elif row['assessmentAction']=='reset':cells[row['key']]=CellRecord('unassessed',actor=actor,updated_at=at)
    collection=AssessmentCollection(ds.digest(p['source']),a.binding_revision+1,cells,DefinitionReview(ds.digest(s['source']),ds.digest(p['source']),actor,at,'Independent reviewed Matrix revision '+ds.digest(p)))
    collection.validate();v['assessments']=collection.to_dict()
    if 'decisions' in v:
        from .project_decisions import basis_matches
        v['decisions']['assessmentBasis']={k:ref for k,ref in s['decisions']['assessmentBasis'].items() if any(row['key']==k and row['assessmentAction']=='retain' for row in m) and basis_matches(s,k,ref) and basis_matches(v,k,ref)}
    for axis in ('capabilities','processes'):
        v['retiredAxisIds'][axis]=sorted(set(s['retiredAxisIds'][axis])|({x['id'] for x in s['source']['content'][axis]}-{x['id'] for x in p['content'][axis]}))
    for row in m:row['newRef']=cell_reference(v,row['key'],None)
    v['transition']=dict(kind='definition-revision',at=at,actor=actor,proposal=dict(id=p['proposalId'],revision=p['revision'],digest='0'*64),reviewSet=reviews or [],approval=approval,mapping=m)
    return v,m

def commit(d,old,new,fault=lambda stage:None):
    ds.need(holds_lock(d.lockpath),'LOCK_REQUIRED');d._load();raw=d.path.read_bytes()
    ds.need(current(d)==old,'STALE');validate_state(new)
    immutable(d,'history',old);fault('history')
    v=copy.deepcopy(d.document);v['schemaVersion']=3 if new['schemaVersion']==2 else 2;v['documentRevision']+=1;v['revisionState']=new
    validate_document(v);fault('validated')
    publish(d.path,v,raw,validate_document,lambda:fault('before-publication'))
    ds.effect_committed()
    fault('published');d.document=v


def store_operation(store,op,*args):
    """Called only for Project stores. Generic stores retain their own contract."""
    d=document_for(store._state_root,store._instance_id,store._adapter)
    if d is None:return False,None
    with guard(d):
        d._load();store._verify_instance()
        if d.document['schemaVersion']==1:
            # Delegate while holding the same lock used by the first revision.
            return True,getattr(store,'_legacy_'+op)(*args)
        s=current(d);definition=source_definition(s['source']);a=AssessmentCollection.from_dict(s['assessments'])
        if op=='get_payload':
            from .store import MatrixPayload
            from .binding import classify_mismatch
            return True,MatrixPayload(definition,a,classify_mismatch(definition,a))
        ds.need(d.document['schemaVersion']!=3,'NATIVE_DECISION_REQUIRED')
        ds.need(op not in ('initialize','rebind'),'REVISION_REQUIRED')
        cell,record,expected=args
        from .store import _assert_valid_expected_revision
        from .persistence import OptimisticConcurrencyError
        _assert_valid_expected_revision(expected,'expectedRevision')
        if cell not in a.cells:raise KeyError(cell)
        if a.cells[cell].revision!=expected:raise OptimisticConcurrencyError('stale cell revision')
        record=copy.deepcopy(record);record.revision=expected+1;record.validate(cell);a.cells[cell]=record;a.validate()
        new=copy.deepcopy(s);new.update(stateRevision=s['stateRevision']+1,previous=state_ref(s),assessments=a.to_dict(),
            transition=dict(kind='assessment-write',at=record.updated_at,actor=record.actor,proposal=None,reviewSet=None,approval=None,mapping=[]))
        commit(d,s,new);return True,a
def saved(d,c):
    p=load_blob(d,'evidence',c['savedRef'])
    ds.exact(p,('proposalId','revision','base','content','mappingIntent','mapping','authors','source','inheritedReviewRefs','lineage','saveProvenance'))
    ds.need(p['proposalId']==c['proposalId'] and p['revision']==c['revision'] and p['base']==c['base'],'IDENTITY_MISMATCH')
    ds.content(p['content']);ds.need(p['source']['content']==p['content'])
    return p

def request_for(d,c,p,s):
    from . import project_revision_review as rr
    _,m=build(s,p,now(),'preview')
    ds.need(m==p['mapping'],'MAPPING_MISMATCH')
    subject=dict(**p['base'],proposalId=p['proposalId'],revision=p['revision'],savedDigest=c['savedRef'],mappingDigest=ds.digest(m),toDefinitionDigest=ds.digest(p['source']),authors=p['authors'],inheritedReviewRefs=p['inheritedReviewRefs'],lineage=p['lineage'],saveProvenance=p['saveProvenance'])
    r=dict(kind='kmad-definition-review-request',schemaVersion=3,subject=subject,proposedSource=p['source'],content=p['content'],mapping=m,affectedAssessments=s['assessments'],ruleSet=rr.O2_REVIEW_RULES_V1,ruleSetDigest=rr.RULE_DIGEST)
    r['requestDigest']=ds.digest(r)
    participant=getattr(d,'participant',None)
    if participant:
        from .project_cross_installation import instruction
        r['crossInstallationGuidance']=instruction(dict(lineage=rr.host_lineage(r)),participant.installation)
        r['crossInstallationGuidance']['field']='independenceDeclaration.crossInstallationDeclaration'
    return r

def expected(session,s,c):return dict(session=session,base=base(s),proposal=proposal_ref(c),controlRevision=c['controlRevision'] if c else 0)

def review_wrappers(d,c,p=None):
    refs=list(dict.fromkeys((p['inheritedReviewRefs'] if p else [])+(c['reviewRefs'] if c else [])))
    results=[]
    for h in refs:
        w=load_blob(d,'evidence',h)
        ds.exact(w,('kind','schemaVersion','response','recordedAt','observedRoute'))
        ds.need(w['kind']=='kmad-project-review-evidence');ds.version(w['schemaVersion']);validate_route(w['observedRoute'])
        results.append(dict(ref=h,**w))
    return results

def read_view(d,session,proposal_id=None,operation_id=None):
    from . import project_revision_review as rr
    s=current(d);c,_=control(d)
    if proposal_id is not None:ds.uid(proposal_id);ds.need(c and c['proposalId']==proposal_id,'NOT_FOUND')
    p=saved(d,c) if c else None
    req=request_for(d,c,p,s) if p and p['base']==base(s) else None
    result = dict(current=s,base=base(s),proposal=p,proposalStatus=c['status'] if c else None,
        request=req,reviews=review_wrappers(d,c,p),
        predecessor=load_blob(d,'evidence',p['lineage']['predecessorProposalRef']) if p and p['lineage']['predecessorProposalRef'] else None,
        changeRefs=change_refs(s['source']['content'],p['content']) if p else [],
        revisionExpected=expected(session,s,c),ruleSet=rr.O2_REVIEW_RULES_V1,ruleSetDigest=rr.RULE_DIGEST)
    if operation_id is not None:
        ds.uid(operation_id)
        result['receipt'] = copy.deepcopy(next((r for r in c['operations'] if r['operationId'] == operation_id), None)) if c else None
    return result

def validate_route(r):
    from .validation import is_utc_timestamp
    ds.exact(r,('sessionId','routingEpoch','connectionId','serverPid','serverStartTime','observedAt')
             + (('participant',) if 'participant' in r else ()) + (('hostLineage',) if 'hostLineage' in r else ()))
    if 'hostLineage' in r:
        from .project_lineage import validate
        validate(r['hostLineage'])
    if 'participant' in r:
        p=r['participant'];ds.exact(p,('installationId','participantId','role','authorizationRevision','credentialRevision'))
        ds.uid(p['installationId']);ds.uid(p['participantId']);ds.need(p['role'] in ('strategy','author','reviewer'))
        integer(p['authorizationRevision'],1);integer(p['credentialRevision'],1)
    ds.uid(r['sessionId']);integer(r['routingEpoch'],1);ds.uid(r['connectionId']);integer(r['serverPid'],1);ds.text(r['serverStartTime']);ds.need(is_utc_timestamp(r['observedAt']))

def mutate(d,session,op,args,route,cancelled=None):
    from . import project_revision_review as rr
    s=current(d);c,raw=control(d);ds.uid(args['operationId']);validate_route(route)
    e=args['expected'];ds.exact(e,('session','base','proposal','controlRevision'))
    ds.need(all(e['session'][k]==session[k] for k in ('sessionId','routingEpoch','documentId','workspaceId','projectId')),'ROUTE_STALE')
    digest=ds.digest(dict(operation=op,arguments=args))
    prior=next((r for r in c['operations'] if r['operationId']==args['operationId']),None) if c else None
    if prior:
        ds.need(prior['inputDigest']==digest,'CONFLICT')
        ds.effect_committed()
        return dict(replayed=True,resultRef=prior['resultRef'],**read_view(d,session))
    ds.need(e==expected(session,s,c),'STALE')
    from .project_file_input import materialize
    args=materialize(op,args)
    if op=='revision_save':
        ds.text(args['contributor']);ds.content(args['content']);lineage=args['lineage'];ds.exact(lineage,('predecessorProposalRef','relations'))
        ds.need(lineage['predecessorProposalRef']==(c['savedRef'] if c else None),'LINEAGE_REQUIRED')
        ds.need(type(lineage['relations']) is list)
        previous=saved(d,c) if c else None
        adopted=is_adopted(s,c)
        new_id=str(uuid.uuid4()) if not c or c['status']=='withdrawn' or adopted else c['proposalId']
        rev=1 if not c or new_id!=c['proposalId'] else c['revision']+1
        newchanges=change_refs(s['source']['content'],args['content']);oldchanges=change_refs(s['source']['content'],previous['content']) if previous else []
        findings=[];inherited=[];authors={args['contributor']};provenance=[]
        if previous and not adopted:
            inherited=list(dict.fromkeys(previous['inheritedReviewRefs']+c['reviewRefs']))
            for h in inherited:
                findings += [h+':'+f['id'] for f in load_blob(d,'evidence',h)['response']['findings'] if f['severity']=='material']
        covered=set();coveredf=set();related=set()
        for r in lineage['relations']:
            ds.exact(r,('priorChangeRefs','newChangeRefs','relation','reason','priorFindingRefs'));ds.text(r['reason'])
            ds.need(r['relation'] in ('carried','modified','excluded','unknown'))
            for field,allowed in [('priorChangeRefs',oldchanges),('newChangeRefs',newchanges),('priorFindingRefs',findings)]:
                ds.need(type(r[field]) is list and set(r[field])<=set(allowed),'LINEAGE_INVALID')
            covered.update(r['priorChangeRefs']);coveredf.update(r['priorFindingRefs'])
            if r['relation']=='excluded':
                # Exact unchanged content cannot be declared unrelated; semantic cases require review.
                for ref in set(r['priorChangeRefs'])&set(newchanges):
                    if ref in change_refs(previous['content'],args['content']):continue
                    raise ds.DraftError('LINEAGE_CONTRADICTION')
            else:related.update(r['priorChangeRefs'])
        if previous and not adopted:ds.need(covered==set(oldchanges) and coveredf==set(findings),'LINEAGE_INCOMPLETE')
        else:ds.need(not lineage['relations'],'LINEAGE_INVALID')
        if previous and not adopted:
            for prov in previous['saveProvenance']:
                if related & set(prov['contributionScope']):
                    x=copy.deepcopy(prov);x['savedVersionRef']=x['savedVersionRef'] or c['savedRef'];provenance.append(x);authors.add(x['declaredContributor'])
        provenance.append(dict(savedVersionRef=None,observedRoute=route,declaredContributor=args['contributor'],contributionScope=newchanges))
        source=dict(kind='kmad-project-definition',schemaVersion=2,projectId=s['projectId'],documentId=s['documentId'],documentPath=s['documentPath'],definitionId='definition-'+s['documentId'],definitionRevision=s['definitionRevision']+1,sourceRevision=rev,sourceContentDigest=ds.digest(args['content']),origin=s['source']['origin'],content=args['content'])
        p=dict(proposalId=new_id,revision=rev,base=base(s),content=args['content'],mappingIntent=args['mappingIntent'],mapping=[],authors=sorted(authors),source=source,inheritedReviewRefs=inherited,lineage=lineage,saveProvenance=provenance)
        _,p['mapping']=build(s,p,now(),'preview');source_definition(source)
        if c:immutable(d,'evidence',c)
        ref=immutable(d,'evidence',p)
        new=dict(kind='kmad-project-revision-proposal',schemaVersion=1,controlRevision=(c['controlRevision'] if c else 0)+1,proposalId=new_id,revision=rev,base=base(s),savedRef=ref,status='saved',reviewRefs=[],operations=copy.deepcopy(c['operations']) if c and new_id==c['proposalId'] else [])
    else:
        ds.need(c and c['status']=='saved','NO_ACTIVE_PROPOSAL');ds.need(not is_adopted(s,c),'ALREADY_ADOPTED')
        p=saved(d,c);ds.need(p['base']==base(s),'STALE');new=copy.deepcopy(c);new['controlRevision']+=1
        if op=='revision_review':
            req=request_for(d,c,p,s);v=rr.validate_response(args['response'],req)
            rr.cross_assessment(req,v,route)
            known=set(p['inheritedReviewRefs'])|set(c['reviewRefs'])
            ds.need(set(v['supersedes'])<=known,'UNKNOWN_REVIEW_REFERENCE')
            for resolution in v['resolutions']:
                ds.need(resolution['reviewRef'] in known,'UNKNOWN_REVIEW_REFERENCE')
                old=load_blob(d,'evidence',resolution['reviewRef'])['response']
                ds.need(resolution['findingId'] in {f['id'] for f in old['findings']},'UNKNOWN_FINDING_REFERENCE')
            ref=immutable(d,'evidence',dict(kind='kmad-project-review-evidence',schemaVersion=1,response=v,recordedAt=now(),observedRoute=route))
            new['reviewRefs'].append(ref)
        else:
            ds.text(args['reason']);new['status']='withdrawn';ref=immutable(d,'evidence',dict(kind='kmad-project-withdrawal',schemaVersion=1,proposal=proposal_ref(c),reason=args['reason'],at=now()))
    new['operations'].append(dict(operationId=args['operationId'],inputDigest=digest,resultRef=ref));validate_control(new)
    ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
    publish(revision_root(d,True)/'proposal.json',new,raw,validate_control,lambda:ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED'))
    ds.effect_committed()
    return dict(replayed=False,resultRef=ref,**read_view(d,session))

def preview(d,session):
    from . import project_revision_review as rr
    view=read_view(d,session);c,_=control(d);ds.need(c and c['status']=='saved' and view['request'],'STALE')
    ds.need(not is_adopted(view['current'],c),'ALREADY_ADOPTED')
    chosen,response,authors=rr.clearance(d,view['proposal'],view['request'],c['reviewRefs'])
    route=next(r['observedRoute'] for r in view['reviews'] if r['ref']==chosen)
    shared=any(p['observedRoute']['connectionId']==route['connectionId'] for p in view['proposal']['saveProvenance'])
    v=dict(expected=view['revisionExpected'],subject=view['request']['subject'],sourceDigest=ds.digest(view['proposal']['source']),mappingDigest=view['request']['subject']['mappingDigest'],reviewSetDigest=ds.digest(c['reviewRefs']),ruleSetDigest=rr.RULE_DIGEST,documentHash=sha(d.path.read_bytes()),controlRevision=c['controlRevision'],selectedReview=chosen,reviewer=response['reviewer'],contributors=authors,routeNotice=('shared' if shared else 'different')+' route / independence not machine-verifiable',labelNotice=rr.LABEL_NOTICE,materials=view)
    v['previewDigest']=ds.digest(v);return v

def adopt(d,session,reviewed,fault=lambda stage:None):
    live=preview(d,session);ds.need(live==reviewed,'REVIEW_STALE')
    s=live['materials']['current'];p=live['materials']['proposal'];c,_=control(d);at=now();actor='Operator via native Matrix revision confirmation'
    approval=dict(at=at,actor=actor,confirmedReviewer=live['reviewer'],confirmedContributors=live['contributors'],requestDigest=live['materials']['request']['requestDigest'],reviewSetDigest=live['reviewSetDigest'],previewDigest=live['previewDigest'])
    new,m=build(s,p,at,actor,approval,c['reviewRefs']);new['transition']['proposal']=proposal_ref(c)
    ds.need(m==p['mapping'],'MAPPING_MISMATCH');commit(d,s,new,fault);return dict(adopted=True,stateRef=state_ref(new))

def history(d,cursor,limit):
    integer(limit,1);ds.need(limit<=20);s=current(d);current_hash=ds.digest(s)
    if cursor is not None:
        ds.exact(cursor,('currentHash','nextHash'));ds.need(cursor['currentHash']==current_hash,'STALE');hexhash(cursor['nextHash'])
        s=load_blob(d,'history',cursor['nextHash']);validate_state(s);ds.need(s['documentId']==d.document['documentId'],'IDENTITY_MISMATCH')
    nodes=[]
    for _ in range(limit):
        nodes.append(dict(reference=state_ref(s),definitionRevision=s['definitionRevision'],transition=s['transition']))
        if s['previous'] is None:return dict(nodes=nodes,cursor=None)
        nextref=s['previous']
        if len(nodes)==limit:return dict(nodes=nodes,cursor=dict(currentHash=current_hash,nextHash=nextref['sha256']))
        s=load_history(d,nextref)

def resolve(d,reference):
    ds.need(type(reference) is dict and 'stateHash' in reference,'AMBIGUOUS_REFERENCE');hexhash(reference['stateHash'])
    s=current(d)
    if ds.digest(s)!=reference['stateHash']:s=load_blob(d,'history',reference['stateHash']);validate_state(s)
    ds.need(s['documentId']==d.document['documentId'] and s['documentPath']==d.document['adoptionRef']['documentPath'],'IDENTITY_MISMATCH')
    ds.need(reference==cell_reference(s,reference.get('key'),ds.digest(s)),'REFERENCE_MISMATCH')
    return dict(reference=reference,cell=next(c for c in s['source']['content']['cells'] if key(c)==reference['key']),assessment=s['assessments']['cells'].get(reference['key']),source=s['source'],transition=s['transition'])
