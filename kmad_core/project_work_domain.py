"""Pure domain preparation; publication belongs exclusively to the common owner."""
import copy
import uuid
from . import draft_store as ds
from .project_work import check, uid, now
from .project_revision import mapping, key
from .assessments import CellRecord, AssessmentCollection, DefinitionReview
from .project_plan_validation import diagnostic_field


def document_description():
    from .draft_protocol import CONTENT, shape_text
    return ('Matrix JSON text: '+shape_text(CONTENT)+'. Provide the complete capabilities × processes cell grid, unique axis/source ids, valid sourceIds; no duplicate coordinates. '
        'Assessment/Feedback JSON: {matrixRef:RecordRef,entries:[{key:string,cellIdentity:object,expectedRevision:integer,status:unassessed|achieved|gap,reason?:string,gap?:string}]}. '
        'Copy matrixRef, key, exact cellIdentity and expectedRevision from the current adopted Matrix/Assessment read. Each applicable Cell appears once at most. gap requires gap text; achieved/gap require reason. No inferred result.')

def parsed(owner, subject, name):
    value=owner.document_content(subject['documents'][name])
    with diagnostic_field('/documents/'+name,'document-json',
                          'valid JSON document without duplicate keys or nonfinite numbers','strategy'):
        return ds.decode(value.encode('utf-8'),16*1024*1024) if isinstance(value,str) else value

def matrix_state(owner):
    ref=owner.m['domainRefs'].get('matrix')
    if not ref:return None
    record=owner.store.resolve(ref);state=copy.deepcopy(record.get('state',{}))
    state.setdefault('source',record['content'])
    a=owner.m['domainRefs'].get('assessment')
    if a:
        content=owner.store.resolve(a)['content'];state['assessments']=content.get('collection',content)
    return state

def prepare(owner,stage,subject,document):
    """Reuse pure Matrix mapping and Cell validation, never old admission."""
    if stage == 'outcome':
        from .project_work_outcome import prepare as outcome_prepare
        return outcome_prepare(owner, subject)
    if stage not in ('matrix-revision','assessment','feedback'):return None
    old=matrix_state(owner);at=now();actor=owner.actor
    if stage=='matrix-revision':
        content=parsed(owner,subject,'matrix')
        from .project_protocol import validate_shape
        from .draft_protocol import CONTENT
        validate_shape(content,CONTENT,'/documents/matrix')
        try:ds.content(content)
        except ds.DraftError:check(False,'/documents/matrix','valid axis identities, source references and complete Cell grid')
        rev=old['source'].get('definitionRevision',1)+1 if old else 1
        source=dict(kind='kmad-project-definition',schemaVersion=2,projectId=owner.store.project,
            documentId=document['documentId'],documentPath=str(owner.d.path),sourceRevision=rev,
            sourceContentDigest=ds.digest(content),origin=document['origin'],content=content,
            definitionId='definition-'+document['documentId'],definitionRevision=rev)
        namespace=uuid.uuid5(uuid.UUID(document['documentId']),ds.digest(content))
        if old:
            oldcells={key(c) for c in old['source']['content']['cells']};keys=oldcells|{key(c) for c in content['cells']}
            intent=parsed(owner,subject,'mappingIntent') if 'mappingIntent' in subject['documents'] else [dict(key=k,reason='Compare registered Cell content and dependencies',predecessors=[k] if k in oldcells else [],contextUnchanged=False) for k in sorted(keys)]
            changes,ids=mapping(old,content,intent,str(namespace));previous=AssessmentCollection.from_dict(old['assessments'])
            cells={r['key']:copy.deepcopy(previous.cells[r['key']]) if r['assessmentAction']=='retain' else CellRecord('unassessed',actor=actor,updated_at=at) for r in changes if r['assessmentAction'] in ('retain','reset')}
            collection=AssessmentCollection(ds.digest(source),previous.binding_revision+1,cells,DefinitionReview(ds.digest(old['source']),ds.digest(source),actor,at,'Approved common Matrix revision'))
            retired={axis:sorted(set(old['retiredAxisIds'][axis])|({x['id'] for x in old['source']['content'][axis]}-{x['id'] for x in content[axis]})) for axis in ('capabilities','processes')}
        else:
            ids={key(c):dict(id=str(uuid.uuid5(namespace,key(c))),semanticRevision=1,activationId=str(uuid.uuid5(namespace,'active:'+key(c))) if c['applies']=='YES' else None) for c in content['cells']}
            collection=AssessmentCollection(ds.digest(source),0,{key(c):CellRecord('unassessed',actor=actor,updated_at=at) for c in content['cells'] if c['applies']=='YES'})
            changes=[];retired=dict(capabilities=[],processes=[])
        collection.validate()
        return dict(source=source,cellIdentities=ids,retiredAxisIds=retired,assessments=collection.to_dict(),mapping=changes,projectId=owner.store.project,documentId=document['documentId'],definitionRevision=rev)
    check(old is not None,'/basis/matrix','adopted Matrix')
    value=parsed(owner,subject,stage);matrix_ref=owner.m['domainRefs']['matrix']
    check(isinstance(value,dict) and value.get('matrixRef')==matrix_ref and isinstance(value.get('entries'),list),'/documents/'+stage,'current matrixRef and entries')
    collection=AssessmentCollection.from_dict(old['assessments']);seen=set()
    for index,row in enumerate(value['entries']):
        check(isinstance(row,dict),'/entries/'+str(index),'assessment entry object')
        k=row.get('key');check(isinstance(k,str) and k in collection.cells and k not in seen,'/entries/key','unique applicable current Cell');seen.add(k)
        check(row.get('cellIdentity')==old['cellIdentities'][k],'/entries/cellIdentity','exact current Cell identity')
        previous=collection.cells[k]
        check(row.get('expectedRevision')==previous.revision,'/entries/expectedRevision','current assessment revision','STALE')
        cell=CellRecord(row.get('status'),gap=row.get('gap',''),reason=row.get('reason',''),revision=previous.revision+1,actor=actor,updated_at=at)
        try:cell.validate(k)
        except ValueError:check(False,'/entries/'+str(index),'valid status, required Gap/reason and assessment revision')
        collection.cells[k]=cell
    collection.validate();return dict(old,assessments=collection.to_dict())

def apply(owner,stage,subject,decision,document):
    prepared=prepare(owner,stage,subject,document)
    if stage=='matrix-revision':
        old=owner.m['domainRefs'].get('matrix')
        matrix=owner.store.record('matrix',dict(id=old['id'] if old else uid(),revision=old['revision']+1 if old else 1,content=prepared['source'],state={k:v for k,v in prepared.items() if k!='assessments'},decisionRef=decision,parentRef=old))
        owner.m['domainRefs']['matrix']=matrix
        document['adoptionRef']=dict(definitionDigest=ds.digest(prepared['source']),instanceId='project-'+document['documentId'],documentPath=str(owner.d.path))
    if prepared is not None and stage != 'outcome':
        old=owner.m['domainRefs'].get('assessment')
        ref=owner.store.record('assessment',dict(id=old['id'] if old else uid(),revision=old['revision']+1 if old else 1,content=dict(matrixRef=owner.m['domainRefs']['matrix'],collection=prepared['assessments']),decisionRef=decision,parentRef=old))
        owner.m['domainRefs']['assessment']=ref
    if stage=='outcome':
        old=owner.m['domainRefs'].get('outcome')
        ref=owner.store.record('outcome',dict(format=2,id=uid(),revision=1,status='ACTIVE',content=prepared['content'],acceptedBasis=prepared['acceptedBasis'],subjectRef=owner.store.resolve(decision)['subjectRef'],parentRef=old,decisionRef=decision,createdAt=now(),updatedAt=now()))
        owner.m['domainRefs']['outcome']=ref

def retained_outcome_next(outcome, plan):
    from .project_work_views import retained_stage
    if outcome and retained_stage(plan, 'plan') and plan.get('outcomeRef') == outcome.get('decisionRef'):
        return ('Feedbackにより評価基礎が更新されています。当時の周回は完了しています。'
                '現在MatrixのGap分析・次Outcome判断へ進んでください。'
                '新しい判断には現在の基礎を使い、必要な再利用適格性を確認してください。')
    return None


def presentation(owner):
    from .project_work_outcome import status
    from .project_work_views import stage_views, comparisons, completion_retention
    from .project_work_store import RecordUnavailable, unavailable
    result=dict(matrix=None,assessment=None,stages=stage_views(owner),comparisons=comparisons(owner),availability='available')
    try:state=matrix_state(owner)
    except RecordUnavailable as exc:
        state=None;result['matrixAvailability']=unavailable(exc);result['availability']='unavailable'
    try:result['outcome']=status(owner)
    except RecordUnavailable as exc:
        result['outcome']=unavailable(exc);result['availability']='unavailable'
    if any(s['availability']=='unavailable' for s in result['stages'].values()):result['availability']='unavailable'
    if state:
        result.update(matrix=state['source']['content'],matrixRef=owner.m['domainRefs']['matrix'],definitionDigest=ds.digest(state['source']),cellIdentities=state['cellIdentities'],assessment=state['assessments'])
    result['retainedCompletion']=completion_retention(owner)
    plan=result['stages'].get('plan',{});outcome=result.get('outcome')
    guidance = retained_outcome_next(outcome, plan)
    if guidance:
        result['outcome']=copy.deepcopy(outcome)
        result['outcome']['reasons']=[guidance]
    return result
