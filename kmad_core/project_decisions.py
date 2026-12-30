"""Project proposals and native decisions; the document is the only authority.

All entry points are called with session -> document locks held. Saving a
proposal never grants authority. Native preview/confirm are private-host only.
"""
import copy
import uuid
from . import draft_store as ds, project_revision as rev
from .project_document import holds_lock, publish
from .assessments import CellRecord
from .validation import is_utc_timestamp

KINDS = ('assessment', 'outcome')
CONSIDERATIONS = {'id': 'kmad-project-assessment-outcome-considerations', 'revision': 1,
    'assessment': {'SC-PROXY': '観測根拠と不確実性に比例した評価理由',
                   'SC-BOUNDARY': '観測事実、AIの主張、本人の判断を区別'},
    'outcome': {'SC-OUTCOME': '目的と必要十分な成果', 'SC-DIRECTNESS': '不要な中間工程を避ける',
                'SC-AUTHORITY': '本人の目的・範囲と採用権限を保持'}}
NORMATIVE = dict(id=CONSIDERATIONS['id'], revision=1, digest=ds.digest(CONSIDERATIONS))
ACTOR = 'Operator via native Project decision'


def input_fields(op):
    from .project_protocol import obj, S, UUID, NUM, HASH, PROPOSAL_REF, EXPECTED, nullable, enum, items, TEXTS
    cell=obj(dict(key=S,cellId=UUID,semanticRevision=dict(type='integer',minimum=1),activationId=UUID,assessmentRevision=NUM))
    base=obj(dict(definitionDigest=HASH,bindingRevision=NUM,cells=items(cell),expectedAuthority=nullable(obj(dict(id=UUID,
        revision=dict(type='integer',minimum=1),status=enum('ACTIVE','CANCELLED')))),evidenceDigests=items(HASH)))
    kind,verb=op.split('_',1)
    if verb=='read':return dict(proposalRef=nullable(PROPOSAL_REF),cursor=nullable(PROPOSAL_REF))
    result=dict(expected=obj(dict(session=EXPECTED,base=base,proposal=nullable(PROPOSAL_REF),controlRevision=NUM)))
    if verb=='withdraw':return dict(result,proposalRef=PROPOSAL_REF)
    fields=dict(rationale=S,ruleConsiderationsInput=obj(dict(considerations=items(obj(dict(ruleId=enum(*CONSIDERATIONS[kind]),reason=S,evidenceIds=TEXTS,limitations=S)),
        minItems=len(CONSIDERATIONS[kind]),maxItems=len(CONSIDERATIONS[kind])))))
    if kind=='assessment':
        from .assessments import STATUSES
        observation=obj(dict(id=S,subject=S,source=S,observedAt=dict(type='string',format='date-time'),method=S,
            claim=S,uncertainty=S,excerpt=S,supersedesObservation=HASH),['id','subject','source','observedAt','method','claim','uncertainty','excerpt'])
        fields.update(entries=items(obj(dict(entryId=S,cell=cell,expectedRevision=NUM,status=enum(*sorted(STATUSES)),gap=S,reason=S,observations=items(observation))),minItems=1),basisCells=items(cell))
    else:
        fields.update(outcomeId=UUID,outcome=S,route=S,scope=S,deferred=S,origin=obj(dict(type=dict(const='matrix'),definitionDigest=HASH,lead=cell,supporting=items(cell))))
    return dict(result,previousRef=nullable(PROPOSAL_REF),contentInput=obj(fields))


def text(v):
    ds.text(v); ds.need(bool(v.strip()))


def identity(s):
    return {k:s[k] for k in ('documentId','projectId','instanceId','documentPath')}


def empty():
    return dict(schemaVersion=1,currentOutcome=None,usedOutcomeIds=[],assessmentBasis={},effects={})


def decisions(s):
    return s.get('decisions', empty())


def authority(s):
    o=decisions(s)['currentOutcome']
    return {k:o[k] for k in ('id','revision','status')} if o else None


def cell_ref(s,k):
    ds.need(k in s['assessments']['cells'],'UNKNOWN_CELL')
    i=s['cellIdentities'][k]
    return dict(key=k,cellId=i['id'],semanticRevision=i['semanticRevision'],
                activationId=i['activationId'],assessmentRevision=s['assessments']['cells'][k]['revision'])


def validate_cell_ref(r):
    ds.exact(r,('key','cellId','semanticRevision','activationId','assessmentRevision'))
    text(r['key']);rev.uid(r['cellId']);rev.uid(r['activationId'])
    rev.integer(r['semanticRevision'],1);rev.integer(r['assessmentRevision'])


def basis_matches(s,k,r):
    i=s['cellIdentities'].get(k);a=s['assessments']['cells'].get(k)
    return bool(i and a and r['cellId']==i['id'] and r['activationId']==i['activationId']
        and r['semanticRevision']==i['semanticRevision'] and r['cellRevision']==a['revision'])


def validate_authority(a):
    if a is None:return
    ds.exact(a,('id','revision','status'));ds.uid(a['id']);rev.integer(a['revision'],1)
    ds.need(a['status'] in ('ACTIVE','CANCELLED'))


def validate_base(b):
    ds.exact(b,('definitionDigest','bindingRevision','cells','expectedAuthority','evidenceDigests'))
    rev.hexhash(b['definitionDigest']);rev.integer(b['bindingRevision']);validate_authority(b['expectedAuthority'])
    ds.need(type(b['cells']) is list and len({r['key'] for r in b['cells']})==len(b['cells']))
    for r in b['cells']:validate_cell_ref(r)
    ds.need(type(b['evidenceDigests']) is list)
    for h in b['evidenceDigests']:rev.hexhash(h)


def evidence(s,refs):
    return sorted({decisions(s)['assessmentBasis'][r['key']]['proposalRef']['digest']
                   for r in refs if r['key'] in decisions(s)['assessmentBasis']})


def base(s,refs,kind):
    return dict(definitionDigest=ds.digest(s['source']),bindingRevision=s['assessments']['bindingRevision'],
        cells=copy.deepcopy(refs),expectedAuthority=authority(s) if kind=='outcome' else None,
        evidenceDigests=evidence(s,refs))


def check_base(s,b,kind):
    validate_base(b)
    ds.need(b['definitionDigest']==ds.digest(s['source']) and b['bindingRevision']==s['assessments']['bindingRevision'],'BASIS_STALE')
    for r in b['cells']:ds.need(r==cell_ref(s,r['key']),'CELL_STALE')
    ds.need(b['evidenceDigests']==evidence(s,b['cells']),'BASIS_STALE')
    if kind=='outcome':ds.need(b['expectedAuthority']==authority(s),'AUTHORITY_STALE')


def validate_decisions(s):
    v=s['decisions'];ds.exact(v,('schemaVersion','currentOutcome','usedOutcomeIds','assessmentBasis','effects'));ds.version(v['schemaVersion'])
    ds.need(type(v['usedOutcomeIds']) is list and len(set(v['usedOutcomeIds']))==len(v['usedOutcomeIds']))
    for i in v['usedOutcomeIds']:ds.uid(i)
    ds.need(type(v['assessmentBasis']) is dict and type(v['effects']) is dict)
    for k,r in v['assessmentBasis'].items():
        ds.exact(r,('cellId','activationId','semanticRevision','cellRevision','proposalRef','entryId','decisionId'))
        ds.need(basis_matches(s,k,r),'ASSESSMENT_BASIS_MISMATCH');rev.validate_proposal_ref(r['proposalRef']);text(r['entryId']);ds.uid(r['decisionId'])
        ds.need(r['decisionId'] in v['effects'])
    for i,e in v['effects'].items():
        ds.uid(i);ds.exact(e,('requestDigest','effectKind','proposalRef','decisionBlobDigest','resultingStateRevision'))
        rev.hexhash(e['requestDigest']);rev.hexhash(e['decisionBlobDigest']);rev.integer(e['resultingStateRevision'],1)
        ds.need(e['resultingStateRevision']<=s['stateRevision'])
        ds.need(e['effectKind'] in ('assessment-batch','outcome-establish','outcome-replace','outcome-reaffirm','outcome-cancel'))
        if e['proposalRef'] is not None:rev.validate_proposal_ref(e['proposalRef'])
    o=v['currentOutcome']
    if o is not None:
        ds.exact(o,('id','revision','status','outcome','route','scope','deferred','origin','acceptedBasis','establishedAt','updatedAt','actor','lastDecisionId'))
        validate_authority({k:o[k] for k in ('id','revision','status')})
        ds.need(o['id'] in v['usedOutcomeIds'] and o['lastDecisionId'] in v['effects'])
        for k in ('outcome','route','scope','deferred','actor'):text(o[k])
        for k in ('establishedAt','updatedAt'):ds.need(is_utc_timestamp(o[k]))
        validate_origin(o['origin']);validate_base(o['acceptedBasis'])


def validate_origin(o):
    ds.exact(o,('type','definitionDigest','lead','supporting'));ds.need(o['type']=='matrix');rev.hexhash(o['definitionDigest'])
    validate_cell_ref(o['lead']);ds.need(type(o['supporting']) is list)
    for r in o['supporting']:validate_cell_ref(r)
    refs=[o['lead'],*o['supporting']];ds.need(len({r['key'] for r in refs})==len(refs))
    return refs


def control(d,s):
    p=rev.revision_root(d)/'decisions-proposals.json'
    if not p.exists():return dict(kind='kmad-project-decision-proposals',schemaVersion=1,identity=identity(s),revision=0,
        assessmentHead=None,outcomeHead=None,withdrawn=[],operations={}),None
    c,raw=rev.read(p);validate_control(c);ds.need(c['identity']==identity(s),'IDENTITY_MISMATCH');return c,raw


def validate_control(c):
    ds.exact(c,('kind','schemaVersion','identity','revision','assessmentHead','outcomeHead','withdrawn','operations'))
    ds.need(c['kind']=='kmad-project-decision-proposals');ds.version(c['schemaVersion']);rev.integer(c['revision'])
    ds.exact(c['identity'],('documentId','projectId','instanceId','documentPath'))
    for k in KINDS:
        if c[k+'Head'] is not None:rev.validate_proposal_ref(c[k+'Head'])
    ds.need(type(c['withdrawn']) is list and type(c['operations']) is dict)
    for r in c['withdrawn']:rev.validate_proposal_ref(r)
    for i,r in c['operations'].items():
        ds.uid(i);ds.exact(r,('inputDigest','resultRef'));rev.hexhash(r['inputDigest']);rev.validate_proposal_ref(r['resultRef'])
    ds.need(len(ds.encode(c))<=rev.LIMIT,'SIZE_LIMIT')


def load_proposal(d,s,ref,kind):
    rev.validate_proposal_ref(ref);p=rev.load_blob(d,'evidence',ref['digest'])
    ds.exact(p,('kind','schemaVersion','id','revision','previousRef','identity','base','content','declaredAuthor','savedAt','routeProvenance'))
    ds.need(p['kind']==kind+'-proposal' and p['id']==ref['id'] and p['revision']==ref['revision'] and p['identity']==identity(s),'IDENTITY_MISMATCH')
    ds.version(p['schemaVersion']);validate_base(p['base']);text(p['declaredAuthor']);ds.need(is_utc_timestamp(p['savedAt']))
    rev.validate_route(p['routeProvenance'])
    if p['previousRef'] is not None:rev.validate_proposal_ref(p['previousRef'])
    validate_content(kind,p['content'],False)
    return p


def validate_content(kind,c,input_mode):
    rulekey='ruleConsiderationsInput' if input_mode else 'ruleConsiderations'
    fields=('entries','rationale','basisCells',rulekey) if kind=='assessment' else ('outcomeId','outcome','route','scope','deferred','origin','rationale',rulekey)
    ds.exact(c,fields);text(c['rationale']);ids=set()
    if kind=='assessment':
        ds.need(type(c['entries']) is list and bool(c['entries']))
        keys=set();entries=set()
        for e in c['entries']:
            ds.exact(e,('entryId','cell','expectedRevision','status','gap','reason','observations'))
            text(e['entryId']);ds.need(e['entryId'] not in entries);entries.add(e['entryId'])
            validate_cell_ref(e['cell']);ds.need(e['cell']['key'] not in keys);keys.add(e['cell']['key'])
            rev.integer(e['expectedRevision']);ds.need(e['expectedRevision']==e['cell']['assessmentRevision']);text(e['reason'])
            CellRecord(e['status'],e['gap'],e['reason'],e['expectedRevision'],rev.now(),'validation').validate(e['cell']['key'])
            ds.need(type(e['observations']) is list and (e['status']!='achieved' or bool(e['observations'])))
            for o in e['observations']:
                optional=('supersedesObservation',) if 'supersedesObservation' in o else ()
                ds.exact(o,('id','subject','source','observedAt','method','claim','uncertainty','excerpt')+optional+(() if input_mode else ('contentDigest',)))
                for k in ('id','subject','source','method','claim','uncertainty','excerpt'):text(o[k])
                ds.need(is_utc_timestamp(o['observedAt']) and o['id'] not in ids);ids.add(o['id'])
                if optional:rev.hexhash(o['supersedesObservation'])
                if not input_mode:ds.need(o['contentDigest']==rev.sha(o['excerpt'].encode('utf-8')),'HASH_MISMATCH')
        ds.need(type(c['basisCells']) is list)
        for r in c['basisCells']:validate_cell_ref(r)
        refs=[e['cell'] for e in c['entries']]+c['basisCells']
    else:
        ds.uid(c['outcomeId'])
        for k in ('outcome','route','scope','deferred'):text(c[k])
        refs=validate_origin(c['origin'])
    rules=c[rulekey];ds.exact(rules,('considerations',) if input_mode else ('considerations','subjectKind','normativeRefs'))
    if not input_mode:ds.need(rules['subjectKind']==kind and rules['normativeRefs']==NORMATIVE,'RULE_CONTRACT_STALE')
    ds.need(type(rules['considerations']) is list)
    ds.need(len(rules['considerations'])==len(CONSIDERATIONS[kind]) and {r['ruleId'] for r in rules['considerations']}==set(CONSIDERATIONS[kind]))
    for r in rules['considerations']:
        ds.exact(r,('ruleId','reason','evidenceIds','limitations'));text(r['reason']);text(r['limitations'])
        ds.need(type(r['evidenceIds']) is list)
        for i in r['evidenceIds']:text(i)
        if kind=='assessment':ds.need(set(r['evidenceIds'])<=ids,'UNKNOWN_EVIDENCE')
    # Duplicate references may arise from entry + rationale; contradictory ones may not.
    result={}
    for r in refs:
        ds.need(r['key'] not in result or result[r['key']]==r,'REFERENCE_MISMATCH');result[r['key']]=r
    return list(result.values())


def expected(session,s,c,kind):
    return dict(session=session,base=base(s,[cell_ref(s,k) for k in s['assessments']['cells']],kind),
                proposal=c[kind+'Head'],controlRevision=c['revision'])


def adopted(s,ref):
    return next((dict(decisionId=i,**e) for i,e in decisions(s)['effects'].items() if e['proposalRef']==ref),None) if ref else None


def proposal_view(d,s,c,kind,ref=None):
    ref=ref or c[kind+'Head']
    if ref is None:return None
    p=load_proposal(d,s,ref,kind);effect=adopted(s,ref)
    status='ADOPTED' if effect else 'WITHDRAWN' if ref in c['withdrawn'] else 'PROPOSED'
    currency='CURRENT'
    try:check_base(s,p['base'],kind)
    except ds.DraftError:currency='REVIEW_REQUIRED'
    return dict(proposalRef=ref,subjectProposalRef=ref,status=status,basis=currency,proposal=p,effect=effect)


def read_view(d,session,kind,ref=None,cursor=None,operation_id=None):
    s=rev.current(d);c,_=control(d,s);view=proposal_view(d,s,c,kind,ref)
    history=[];r=cursor
    for _ in range(20):
        if r is None:break
        p=load_proposal(d,s,r,kind);history.append(dict(proposalRef=r,proposal=p));r=p['previousRef']
    result = dict(decisionExpected=expected(session,s,c,kind),current=view,history=history,cursor=r,
        cellRefs=[cell_ref(s,k) for k in s['assessments']['cells']],considerations=CONSIDERATIONS[kind],
        authority=authority(s),stateRef=rev.state_ref(s))
    if operation_id is not None:
        ds.uid(operation_id)
        receipt = c['operations'].get(operation_id)
        # The decision control is shared; do not return an Outcome record via
        # an Assessment-specific reader (or vice versa).
        if receipt is not None:
            try:
                load_proposal(d, s, receipt['resultRef'], kind)
            except ds.DraftError:
                receipt = None
        result['receipt'] = copy.deepcopy(receipt)
    return result


def observation_digests(d,s,basis):
    """Only observations for the Outcome's referenced Cells, not sibling entries."""
    keys={r['key'] for r in basis['cells']};result=set()
    for digest in basis['evidenceDigests']:
        raw=rev.load_blob(d,'evidence',digest)
        p=load_proposal(d,s,dict(id=raw['id'],revision=raw['revision'],digest=digest),'assessment')
        for e in p['content']['entries']:
            if e['cell']['key'] in keys:result.update(o['contentDigest'] for o in e['observations'])
    return result


def check_superseded(d,s,entries):
    wanted={o['supersedesObservation'] for e in entries for o in e['observations'] if 'supersedesObservation' in o}
    if not wanted:return
    known=set()
    for effect in decisions(s)['effects'].values():
        if effect['effectKind']!='assessment-batch':continue
        p=load_proposal(d,s,effect['proposalRef'],'assessment')
        known.update(o['contentDigest'] for e in p['content']['entries'] for o in e['observations'])
    ds.need(wanted<=known,'UNKNOWN_OBSERVATION')


def mutate(d,session,op,args,route,cancelled=None):
    ds.need(holds_lock(d.lockpath),'LOCK_REQUIRED');kind,action=op.split('_');s=rev.current(d);c,raw=control(d,s)
    ds.uid(args['operationId']);rev.validate_route(route);e=args['expected'];digest=ds.digest(dict(operation=op,arguments=args))
    ds.need(all(e['session'][k]==session[k] for k in ('sessionId','routingEpoch','documentId','workspaceId','projectId')),'ROUTE_STALE')
    prior=c['operations'].get(args['operationId'])
    if prior:
        ds.need(prior['inputDigest']==digest,'CONFLICT');ds.effect_committed();return dict(replayed=True,resultRef=prior['resultRef'],**read_view(d,session,kind))
    ds.need(e['proposal']==c[kind+'Head'] and e['controlRevision']==c['revision'],'STALE')
    from .project_file_input import materialize
    args=materialize(op,args)
    if action=='save':
        ds.need(args['previousRef']==c[kind+'Head'],'STALE');text(args['declaredAuthor'])
        content=copy.deepcopy(args['contentInput']);refs=validate_content(kind,content,True)
        # The agent copies opaque read references; it never computes hashes.
        observed=e['base'];validate_base(observed)
        ds.need(all(r in observed['cells'] for r in refs),'UNOBSERVED_BASIS')
        b=dict(observed,cells=refs,evidenceDigests=evidence(s,refs));check_base(s,b,kind)
        if kind=='outcome':
            ds.need(content['origin']['definitionDigest']==b['definitionDigest'],'BASIS_STALE')
            ds.need(content['outcomeId'] not in decisions(s)['usedOutcomeIds'],'OUTCOME_ID_USED')
            ds.need(all(i in b['evidenceDigests'] for r in content['ruleConsiderationsInput']['considerations'] for i in r['evidenceIds']),'UNKNOWN_EVIDENCE')
        else:
            check_superseded(d,s,content['entries'])
            for entry in content['entries']:
                for o in entry['observations']:o['contentDigest']=rev.sha(o['excerpt'].encode('utf-8'))
        rules=content.pop('ruleConsiderationsInput');content['ruleConsiderations']=dict(rules,subjectKind=kind,normativeRefs=copy.deepcopy(NORMATIVE))
        previous=c[kind+'Head'];continuing=previous and previous not in c['withdrawn'] and not adopted(s,previous)
        p=dict(kind=kind+'-proposal',schemaVersion=1,id=previous['id'] if continuing else str(uuid.uuid4()),
            revision=previous['revision']+1 if continuing else 1,previousRef=previous,identity=identity(s),base=b,
            content=content,declaredAuthor=args['declaredAuthor'],savedAt=rev.now(),routeProvenance=route)
        ds.need(len(ds.encode(p))<=2*1024*1024,'SIZE_LIMIT');validate_content(kind,content,False)
        ref=dict(id=p['id'],revision=p['revision'],digest=rev.immutable(d,'evidence',p));c[kind+'Head']=ref
    else:
        ref=args['proposalRef'];ds.need(ref==c[kind+'Head'] and ref is not None,'STALE');text(args['reason'])
        ds.need(not adopted(s,ref),'ALREADY_ADOPTED');load_proposal(d,s,ref,kind)
        if ref not in c['withdrawn']:c['withdrawn'].append(ref)
        rev.immutable(d,'evidence',dict(kind='kmad-project-decision-withdrawal',proposalRef=ref,reason=args['reason'],at=rev.now(),route=route))
    c['revision']+=1;c['operations'][args['operationId']]=dict(inputDigest=digest,resultRef=ref)
    check=lambda:ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
    check();publish(rev.revision_root(d,True)/'decisions-proposals.json',c,raw,validate_control,check)
    ds.effect_committed()
    return dict(replayed=False,resultRef=ref,**read_view(d,session,kind))


def prepare(d,session,kind,ref=None,action=None):
    s=rev.current(d);c,_=control(d,s);ds.need(kind in KINDS)
    verify_evidence(d,s)
    reason='';selected=[];p=None
    if action is None:
        ds.need(ref is not None and ref==c[kind+'Head'] and ref not in c['withdrawn'],'PROPOSAL_STALE')
        ds.need(not adopted(s,ref),'ALREADY_ADOPTED');p=load_proposal(d,s,ref,kind);check_base(s,p['base'],kind)
        b=p['base'];reason=p['content']['rationale']
        if kind=='assessment':action='assessment-batch';selected=[e['entryId'] for e in p['content']['entries']]
        else:
            ds.need(p['content']['outcomeId'] not in decisions(s)['usedOutcomeIds'],'OUTCOME_ID_USED')
            action='outcome-replace' if authority(s) and authority(s)['status']=='ACTIVE' else 'outcome-establish'
    else:
        ds.need(kind=='outcome' and action in ('outcome-reaffirm','outcome-cancel') and ref is None)
        o=decisions(s)['currentOutcome'];ds.need(o is not None and o['status']=='ACTIVE','NO_CURRENT')
        refs=[]
        if action=='outcome-reaffirm':
            for old in validate_origin(o['origin']):
                r=cell_ref(s,old['key']);ds.need(all(r[k]==old[k] for k in ('cellId','semanticRevision','activationId')),'REPLACE_REQUIRED');refs.append(r)
        b=base(s,refs,'outcome');reason='現在の根拠を確認して同じOutcomeを再確認する' if action=='outcome-reaffirm' else '現在のOutcomeを取り消す'
    request=dict(identity=identity(s),action=action,proposalRef=ref,selectedEntryIds=selected,expectedAuthority=authority(s) if kind=='outcome' else None,
        basis=b,ruleContractRef=NORMATIVE,reason=reason)
    counts={status:0 for status in ('gap','achieved','unassessed')}
    if kind=='assessment':
        for e in p['content']['entries']:counts[e['status']]+=1
    summary=dict(project=s['source']['content']['name'][:160],revision=ref['revision'] if ref else authority(s)['revision'],
        count=len(selected),counts=counts,exceptions=reason[:360],action=action)
    return dict(request=request,requestDigest=ds.digest(request),session={k:session[k] for k in ('sessionId','routingEpoch','documentId','workspaceId','projectId')},summary=summary)


def preview(d,session,kind,ref=None,action=None):
    p=prepare(d,session,kind,ref,action);p['decisionId']=str(uuid.uuid4());p['previewDigest']=ds.digest(p);return p


def confirm(d,session,p,fault=lambda stage:None):
    ds.need(holds_lock(d.lockpath),'LOCK_REQUIRED');s=rev.current(d);req=p['request'];kind='assessment' if req['action']=='assessment-batch' else 'outcome'
    ds.need(identity(s)==req['identity'] and all(session[k]==v for k,v in p['session'].items()),'ROUTE_STALE')
    ds.need(ds.digest({k:v for k,v in p.items() if k!='previewDigest'})==p['previewDigest'],'REVIEW_STALE')
    effect=decisions(s)['effects'].get(p['decisionId'])
    if effect:
        ds.need(effect['requestDigest']==p['requestDigest'],'CONFLICT');ds.effect_committed();return dict(adopted=True,replayed=True,decisionId=p['decisionId'],effect=effect)
    fresh=prepare(d,session,kind,req['proposalRef'],req['action'] if req['proposalRef'] is None else None)
    ds.need(fresh=={k:p[k] for k in fresh},'REVIEW_STALE')
    new=copy.deepcopy(s);new['schemaVersion']=2;new['decisions']=copy.deepcopy(decisions(s));v=new['decisions'];at=rev.now()
    new.update(stateRevision=s['stateRevision']+1,previous=rev.state_ref(s),initialRef=s['initialRef'] or rev.state_ref(s))
    new['transition']=dict(kind=req['action'],at=at,actor=ACTOR,proposal=None,reviewSet=None,approval=None,mapping=[])
    proposal=load_proposal(d,s,req['proposalRef'],kind) if req['proposalRef'] else None
    if kind=='assessment':
        for e in proposal['content']['entries']:
            k=e['cell']['key'];r=CellRecord(e['status'],e['gap'],e['reason'],e['expectedRevision']+1,at,ACTOR);r.validate(k)
            new['assessments']['cells'][k]=r.to_dict();i=new['cellIdentities'][k]
            v['assessmentBasis'][k]=dict(cellId=i['id'],activationId=i['activationId'],semanticRevision=i['semanticRevision'],cellRevision=r.revision,
                proposalRef=req['proposalRef'],entryId=e['entryId'],decisionId=p['decisionId'])
    elif proposal:
        c=proposal['content'];v['usedOutcomeIds'].append(c['outcomeId'])
        v['currentOutcome']=dict(id=c['outcomeId'],revision=1,status='ACTIVE',**{k:c[k] for k in ('outcome','route','scope','deferred','origin')},
            acceptedBasis=req['basis'],establishedAt=at,updatedAt=at,actor=ACTOR,lastDecisionId=p['decisionId'])
    else:
        o=v['currentOutcome'];o['revision']+=1;o.update(updatedAt=at,actor=ACTOR,lastDecisionId=p['decisionId'])
        if req['action']=='outcome-cancel':o['status']='CANCELLED'
        else:o['acceptedBasis']=req['basis']
    blob=dict(kind='kmad-project-native-decision',schemaVersion=1,**req,decisionId=p['decisionId'],requestDigest=p['requestDigest'],
        actor=ACTOR,decidedAt=at,previousStateRef=rev.state_ref(s),resultingStateRevision=new['stateRevision'])
    digest=rev.immutable(d,'evidence',blob)
    effect=dict(requestDigest=p['requestDigest'],effectKind=req['action'],proposalRef=req['proposalRef'],decisionBlobDigest=digest,resultingStateRevision=new['stateRevision'])
    v['effects'][p['decisionId']]=effect;rev.commit(d,s,new,fault)
    return dict(adopted=True,replayed=False,decisionId=p['decisionId'],effect=effect,stateRef=rev.state_ref(new))


def status(d,decision_id,expected_identity):
    s=rev.current(d);ds.need(identity(s)==expected_identity,'IDENTITY_MISMATCH');ds.uid(decision_id)
    effect=decisions(s)['effects'].get(decision_id);available=False
    if effect:
        try:
            blob=rev.load_blob(d,'evidence',effect['decisionBlobDigest'])
            ds.need(blob['identity']==identity(s) and blob['decisionId']==decision_id and blob['requestDigest']==effect['requestDigest'],'EVIDENCE_MISMATCH')
            if effect['proposalRef'] is not None:load_proposal(d,s,effect['proposalRef'],'assessment' if effect['effectKind']=='assessment-batch' else 'outcome')
            available=True
        except (ds.DraftError,OSError,ValueError,KeyError):pass
    return dict(decisionId=decision_id,effect=effect,evidenceAvailable=available,currentRef=authority(s),stateRef=rev.state_ref(s))


def decision_view(d,s=None,c=None):
    s=s if s is not None else rev.current(d);c=c if c is not None else control(d,s)[0];o=decisions(s)['currentOutcome'];currency='NO_CURRENT'
    verify_evidence(d,s)
    if o:
        currency='CURRENT'
        try:check_base(s,dict(o['acceptedBasis'],expectedAuthority=authority(s)),'outcome')
        except ds.DraftError:currency='REVIEW_REQUIRED'
    proposals={k:proposal_view(d,s,c,k) for k in KINDS};issues=[]
    ap=proposals['assessment']
    if ap and ap['status']=='PROPOSED' and any('supersedesObservation' in obs for e in ap['proposal']['content']['entries'] for obs in e['observations']):
        issues.append('新しい観測の主張があります。根拠を確認してください。')
        if o and o['status']=='ACTIVE':
            referenced={r['key'] for r in o['acceptedBasis']['cells']}
            superseded={obs['supersedesObservation'] for e in ap['proposal']['content']['entries'] if e['cell']['key'] in referenced for obs in e['observations'] if 'supersedesObservation' in obs}
            if superseded & observation_digests(d,s,o['acceptedBasis']):currency='REVIEW_REQUIRED'
    payload=dict(id=o['id'],target=s['source']['content']['context']['purpose'],**{k:o[k] for k in ('origin','outcome','route','scope','deferred')}) if o else None
    view=dict(schemaVersion=1,identity=identity(s),stateRef=rev.state_ref(s),controlRevision=c['revision'],
        authority=dict(validity=o['status'] if o else 'NO_CURRENT',currentRef=authority(s),payload=payload,basis=currency),
        assessmentProposal=proposals['assessment'],outcomeProposal=proposals['outcome'],issues=issues)
    validate_decision_view(view);return view


def verify_evidence(d,s):
    """Current provenance must remain readable, not just a dangling digest."""
    seen={}
    for k,r in decisions(s)['assessmentBasis'].items():
        ref=r['proposalRef'];h=ref['digest']
        if h not in seen:seen[h]=load_proposal(d,s,ref,'assessment')
        entry=next((e for e in seen[h]['content']['entries'] if e['entryId']==r['entryId']),None)
        ds.need(entry is not None and entry['cell']['key']==k and entry['expectedRevision']+1==r['cellRevision'],'EVIDENCE_MISMATCH')
    # Immutable decision records preserve prior basis and historical outcome changes.
    for i,e in decisions(s)['effects'].items():
        b=rev.load_blob(d,'evidence',e['decisionBlobDigest'])
        ds.need(b['identity']==identity(s) and b['decisionId']==i and b['requestDigest']==e['requestDigest']
                and b['proposalRef']==e['proposalRef'] and b['action']==e['effectKind'],'EVIDENCE_MISMATCH')
        if e['proposalRef'] is not None and e['proposalRef']['digest'] not in seen:
            seen[e['proposalRef']['digest']]=load_proposal(d,s,e['proposalRef'],'assessment' if e['effectKind']=='assessment-batch' else 'outcome')


def validate_decision_view(v):
    ds.exact(v,('schemaVersion','identity','stateRef','controlRevision','authority','assessmentProposal','outcomeProposal','issues'))
    ds.version(v['schemaVersion']);rev.validate_ref(v['stateRef']);rev.integer(v['controlRevision'])
    ds.exact(v['authority'],('validity','currentRef','payload','basis'))
    ds.need(v['authority']['validity'] in ('ACTIVE','CANCELLED','NO_CURRENT'))
    ds.need(v['authority']['basis'] in ('CURRENT','REVIEW_REQUIRED','NO_CURRENT'));validate_authority(v['authority']['currentRef'])
    ds.need(type(v['issues']) is list)
