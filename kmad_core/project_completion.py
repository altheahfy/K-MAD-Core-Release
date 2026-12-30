"""Target Completion: author B-check, independent review, one native decision.

The Project document publishes immutable references and operation receipts together.
No Governor mutation and no public Operator capability.
"""
import copy
from .project_plan_validation import text as diagnostic_text
from .project_plan_validation import diagnostic_field
from .project_plan_validation import gate, require, diagnosed, problem as project_problem
import uuid
from pathlib import Path
from . import draft_store as ds, project_execution as plan, project_design as design
from . import project_implementation as impl, project_revision as rev
from . import project_lineage as lineage
from .plan_governance import digest
from .project_document import publish, validate_document, holds_lock
from .project_plan_read import page, MCP_READ
from .project_source_scan import effect_guard
from .validation import is_utc_timestamp
from . import project_verification as verification

KINDS = ('bcheck', 'evaluation', 'decision', 'withdrawal')
WRITES = frozenset(('completion_submit','completion_withdraw','completion_evaluate'))
LENSES = ('cross-stage','prior-findings','current-correspondence','independent-search')
VERDICTS = ('PASS','FAIL','REVIEW_REQUIRED')
identity = plan.identity


def input_payload(operation):
    from .project_protocol import obj,S,RECORD_REF,items,enum
    prose=dict(type='string',maxLength=1048576);refs=items(RECORD_REF,maxItems=1024,uniqueItems=True)
    if operation=='completion_withdraw':return obj(dict(bcheckRef=RECORD_REF,reason=prose))
    if operation=='completion_evaluate':return verification.review_schema('completion',RECORD_REF)
    common=verification.review_schema('completion',RECORD_REF)['properties']
    return obj(dict(verificationVersion=dict(const=2),verdict=enum(*VERDICTS),summary=prose,
        acChecks=items(obj(dict(acId=S,result=enum(*verification.RESULTS),reason=prose,evidenceRefs=refs),['acId','result','reason']),maxItems=1024),
        verificationResults=items(verification.result_schema(RECORD_REF),maxItems=1024),findings=common['findings'],
        priorDispositions=common['priorDispositions'],limitations=prose,operatorCheck=impl.operator_schema()),
        ['verificationVersion','verdict','summary','acChecks'])

def empty():
    return dict(version=1, controlRevision=0, heads={}, records={k: [] for k in KINDS},
                withdrawn=[], decisions={}, operations={})


def state(d, *, cache=None):
    return copy.deepcopy(d.document.get('completion', empty()))


def reference(ref):
    ds.exact(ref, ('kind', 'id', 'revision', 'digest'))
    ds.need(ref['kind'] in KINDS, 'COMPLETION_REFERENCE_INVALID')
    ds.uid(ref['id']); ds.integer(ref['revision']); rev.hexhash(ref['digest'])
    ds.need(ref['revision'] > 0)


def validate_state(c):
    ds.exact(c, ('version','controlRevision','heads','records','withdrawn','decisions','operations'))
    ds.need(type(c['version']) is int and c['version'] == 1, 'UNKNOWN_SCHEMA_VERSION')
    ds.integer(c['controlRevision'], 0); ds.exact(c['records'], KINDS)
    for kind, refs in c['records'].items():
        ds.need(type(refs) is list)
        ds.need(len({digest(r) for r in refs}) == len(refs))
        for ref in refs:
            reference(ref); ds.need(ref['kind'] == kind)
    for field in ('heads','decisions','operations'): ds.need(type(c[field]) is dict)
    ds.need(type(c['withdrawn']) is list)
    for rid, ref in c['heads'].items():
        ds.uid(rid); ds.need(ref in c['records']['bcheck'])
    for ref in c['withdrawn']: ds.need(ref in c['records']['bcheck'])
    for subject, ref in c['decisions'].items():
        rev.hexhash(subject); ds.need(ref in c['records']['decision'])
    for oid, receipt in c['operations'].items():
        ds.uid(oid); ds.exact(receipt, ('writer','inputDigest','resultRefs'))
        rev.hexhash(receipt['inputDigest']); ds.need(type(receipt['resultRefs']) is list and receipt['resultRefs'])
        for ref in receipt['resultRefs']: ds.need(ref in c['records'][ref['kind']])


def read(d, c, ref, kind=None, *, cache=None):
    reference(ref)
    ds.need(ref in c['records'][ref['kind']] and (kind is None or ref['kind'] == kind), 'UNKNOWN_COMPLETION_REFERENCE')
    record = rev.load_blob(d, 'evidence', ref['digest'],cache=cache)
    ds.need(record['kind'] == 'completion-'+ref['kind'] and record['id'] == ref['id']
            and record['revision'] == ref['revision'] and record['identity'] == identity(d), 'COMPLETION_REFERENCE_MISMATCH')
    return record


def save(d, c, kind, content, writer, previous=None, *, cache=None):
    record = dict(kind='completion-'+kind, id=previous['id'] if previous else str(uuid.uuid4()),
                  revision=previous['revision']+1 if previous else 1, identity=identity(d), writer=writer,
                  content=copy.deepcopy(content), previousRef=previous, at=rev.now())
    ref = dict(kind=kind,id=record['id'],revision=record['revision'],digest=rev.immutable(d,'evidence',record))
    c['records'][kind].append(ref)
    return ref


def publish_receipt(d, c, oid, writer, fingerprint, refs, cancelled=None, *, cache=None):
    ds.need(holds_lock(d.lockpath), 'LOCK_REQUIRED')
    c['operations'][oid] = dict(writer=writer,inputDigest=fingerprint,resultRefs=refs)
    c['controlRevision'] += 1
    value = copy.deepcopy(d.document); value['completion'] = c; value['documentRevision'] += 1
    publish(d.path, value, d.path.read_bytes(), validate_document,
            lambda: ds.need(cancelled is None or not cancelled.is_set(), 'CANCELLED'))
    d.document = value
    ds.effect_committed()
    return dict(resultRef=refs[-1],resultRefs=refs,replayed=False)


@diagnosed('/subject','accepted-implementation-current','current accepted Implementation with matching claim, approval and admission','author',path_base='request')
def accepted_basis(d, rid, registry, *, cache=None):
    c = impl.state(d, cache=cache); pair = c['decisions'].get(rid)
    ds.need(pair, 'COMPLETION_IMPLEMENTATION_REQUIRED')
    from .project_saved_decision import implementation as saved_implementation
    saved_implementation(d,c,rid,registry,cache=cache)
    approval = impl.read(d,c,pair['approvalRef'],'approval', cache=cache)['content']
    b=approval['basis']
    fixed=plan.load(d,b['fixedPlanRef'], cache=cache)['content']['request']
    prop=design.read(d,design.state(d, cache=cache),b['designProposalRef'], cache=cache)['content']
    admission = impl.read(d,c,pair['admissionRef'],'admission', cache=cache)['content']
    ds.need(approval['admissionRef']==pair['admissionRef'] and
            all(approval[k]==admission[k] for k in ('basis','claimRef','evaluationRef')),
            'COMPLETION_IMPLEMENTATION_STALE')
    claim = impl.read(d,c,approval['claimRef'],'claim', cache=cache)
    ds.need(claim['content']['basis']==b and approval['claimRef'] not in c['withdrawn'],
            'COMPLETION_IMPLEMENTATION_STALE')
    rules=plan.rules()
    subject=dict(identity=identity(d), **{k:v for k,v in b.items() if k!='ruleSetDigest'},
                 implementationClaimRef=approval['claimRef'], implementationEvaluationRef=approval['evaluationRef'],
                 implementationAdmissionRef=pair['admissionRef'], implementationApprovalRef=pair['approvalRef'],
                 ruleSetRef=dict(id=rules['id'],revision=rules['revision'],digest=rules['digest']))
    return subject,fixed,prop,claim


def expected(d, session, c, rid, context, *, cache=None):
    ds.uid(rid)
    return dict(session=session,controlRevision=c['controlRevision'],roundId=rid,
                bindingRef=design.state(d, cache=cache)['rounds'].get(rid),bcheckRef=c['heads'].get(rid),
                authorizationRevision=context.authorization_revision if context else None)


def prior_findings(d,c,subject,before=None,*,cache=None):
    return impl.prior_scope(d,subject,'completion',before=before,cache=cache)





def build(d,c,rid,payload,writer,registry,accepted=None,*,cache=None):
    from .project_plan_validation import exact
    exact(payload,('verificationVersion','verdict','summary','acChecks'),'/payload',('verificationResults','findings','priorDispositions','limitations','operatorCheck'))
    require(type(payload['verificationVersion']) is int and payload['verificationVersion']==2,'/payload/verificationVersion','version','2')
    subject,fixed,prop,claim=accepted or accepted_basis(d,rid,registry,cache=cache)
    ds.need(digest(subject) not in c['decisions'],'COMPLETION_ALREADY_DECIDED')
    require(payload['verdict'] in VERDICTS,'/payload/verdict','enum','verdict')
    for k in ('summary','limitations'):
        if k in payload:plan.structure.prose(payload[k],'/payload/'+k)
    plan.structure.array(payload['acChecks'],'/payload/acChecks');known=set(fixed['coverage']['acIds']);seen=set()
    for i,row in enumerate(payload['acChecks']):
        p=f'/payload/acChecks/{i}';exact(row,('acId','result','reason'),p,('evidenceRefs',))
        require(row['acId'] in known and row['acId'] not in seen,p+'/acId','membership','unique fixed AC');seen.add(row['acId'])
        require(row['result'] in verification.RESULTS,p+'/result','enum','AC result');plan.structure.prose(row['reason'],p+'/reason')
    prior=prior_findings(d,c,subject,cache=cache);verification.validate_prior_response(payload,prior,verification.validate_record_ref)
    if 'operatorCheck' in payload:impl.operator_check(payload['operatorCheck'],prop['verificationConditions'],'completion')
    # Reuse the common finding validator without inventing an extra review record.
    check=dict(verificationVersion=2,requestDigest='0'*64,ruleResults=[],review=dict(report='',fidelity='unknown'),
        nonContribution='',lineageAssessment=dict(conclusion='unknown',reason=''),findings=payload.get('findings',[]))
    verification.validate_review(check,'completion',verification.validate_record_ref)
    contributors=set(claim['content']['contributors'])|set(prop['contributors'])|set(lineage.current(d)['contributors'])|{lineage.key(writer)}
    canonical=[subject[k] for k in subject if k.endswith('Ref') and k not in ('outcomeRef','ruleSetRef')]+[x['target']['recordRef'] for x in prior]
    for use in verification.collect_refs(payload,'completion'):
        r=use['ref'];verification.validate_record_ref(r)
        if r['kind']=='observation':
            obs=impl.observation(d,r,cache=cache)
            if obs['content']['classification']=='substantive-contribution':contributors.add(lineage.key(obs['writer']))
        else:require(r in canonical,use['paths'][0],'membership','current canonical reference')
    verification.check_results(prop['verificationConditions'],payload.get('verificationResults',[]),'completion',
        actuals=claim['content']['executedTests'],actual_ref=subject['implementationClaimRef'],validate_ref=verification.validate_record_ref,
        allowed_refs=[u['ref'] for u in verification.collect_refs(payload,'completion')]+canonical)
    old=c['heads'].get(rid)
    if old:contributors.update(read(d,c,old,cache=cache)['content']['contributors'])
    return dict(payload,subject=subject,subjectDigest=digest(subject),contributors=sorted(contributors))


@diagnosed('/bcheckRef','bcheck-binding','current non-withdrawn B-check bound to the exact accepted subject','author',path_base='state')
def bound_bcheck(d,c,rid,registry,accepted=None, *, cache=None):
    """Shared immutable binding check; no SC collection or clearance grant."""
    head=c['heads'].get(rid);ds.need(head and head not in c['withdrawn'],'NO_CURRENT_BCHECK')
    record=read(d,c,head,'bcheck', cache=cache);subject,fixed,prop,claim=accepted or accepted_basis(d,rid,registry, cache=cache)
    require(record['content'].get('verificationVersion')==2,'/bcheck/verificationVersion','version','1','COMPLETION_MIGRATION_REQUIRED')
    ds.need(record['content']['subjectDigest']==digest(record['content']['subject']),'COMPLETION_BCHECK_INVALID')
    ds.need(record['content']['subject']==subject and record['content']['subjectDigest']==digest(subject),'COMPLETION_SUBJECT_STALE')
    impl.active_writer(registry,record['writer'],'author')
    return head,record,subject,fixed,prop,claim


def bcheck_passes(content):
    return content['verdict']=='PASS' and bool(content['acChecks']) and all(r['result']=='PASS' for r in content['acChecks']) and not any(f['severity'] in ('blocker','material') for f in content.get('findings',[]))


def request(d,c,rid,registry,before=None,accepted=None,*,cache=None):
    head,record,subject,fixed,prop,claim=bound_bcheck(d,c,rid,registry,accepted,cache=cache)
    prior=[x for x in prior_findings(d,c,subject,before,cache=cache) if x['target']['recordRef']!=head]
    value=dict(subject=subject,subjectDigest=digest(subject),bcheckRef=head,bcheck=record,fixedRequest=fixed,
        implementation=claim,effectiveDesign=prop['effective'],ruleSet=plan.rules(),priorTargets=prior,
        lineage=lineage.merge(lineage.current(d),dict(contributors=record['content']['contributors'],unknown=False)),
        attributionState=plan.state(d,cache=cache).get('attributionState'),verificationVersion=2,structureContractVersion=5,dependencyContractVersion=4)
    ic=impl.state(d,cache=cache);evaluation=impl.read(d,ic,subject['implementationEvaluationRef'],'evaluation',cache=cache)['content']
    approval=impl.read(d,ic,subject['implementationApprovalRef'],'approval',cache=cache)['content']
    value.update(verificationConditions=prop['verificationConditions'],verificationState=dict(stage='completion'),
        implementationVerification=evaluation['verificationBinding'],definitionObservations=prop['localObservations'],operatorConfirmation=approval['operatorConfirmation'])
    value['canonicalRefs']=[head,*[subject[k] for k in subject if k.endswith('Ref') and k not in ('outcomeRef','ruleSetRef')],*[x['target']['recordRef'] for x in prior]]
    value['acChecks']=[next((dict(r,derived=False) for r in record['content']['acChecks'] if r['acId']==k),dict(acId=k,result='UNKNOWN',reason='未提出',derived=True)) for k in fixed['coverage']['acIds']]
    value['operatorCheck']=impl.operator_items(record['content'] if 'operatorCheck' in record['content'] else claim['content'],prop['verificationConditions'],'completion')
    refs=target_refs(d,value,{},cache=cache)
    value['evidenceFacts']=plan.resolve_verification_facts(d,[(r,impl.observation(d,r,defined=value['definitionObservations'],cache=cache)) for r in refs.values() if r['kind']=='observation'],cache=cache)
    from .project_cross_installation import instruction
    value['requestDigest']=digest({k:v for k,v in value.items() if k!='evidenceFacts'})
    value['crossInstallationGuidance']=instruction(value,registry.load()[0]['installationId'])
    return value


def target_refs(d,req,response,*,cache=None):
    refs={digest(r):r for r in req['canonicalRefs']}
    uses=verification.collect_refs(req['implementation']['content'],'implementation')+verification.collect_refs(req['bcheck']['content'],'completion')+verification.collect_refs(response,'completion',review=True)
    inherited=[r for row in req['implementationVerification']['results'] for r in row.get('evidenceRefs',[])]
    for r in [u['ref'] for u in uses]+inherited:
        verification.validate_record_ref(r)
        if r['kind']=='observation':impl.observation(d,r,defined=req['definitionObservations'],cache=cache)
        else:require(digest(r) in refs,'/payload','membership','current request reference')
        refs[digest(r)]=r
    return refs


def bound_observation(d,ref,outcome, *, cache=None):
    # The caller has just validated accepted_basis under the Project lock. Compare
    # every immutable observation against that exact Outcome instead of rebuilding
    # the full authority projection once per occurrence of the same reference.
    verification.validate_record_ref(ref)
    ds.need(ref['kind']=='observation' and ref in d.document.get('execution',{}).get('records',{}).get('observation',[]),'COMPLETION_EVIDENCE_UNVERIFIED')
    record=plan.load(d,ref, cache=cache)
    ds.need(record['subject']==outcome,'COMPLETION_EVIDENCE_UNVERIFIED')
    return record


def bound_refs(d,values,outcome,nonempty=False,path=None, *, cache=None):
    ds.need(type(values) is list and (values or not nonempty))
    ds.need(len({digest(r) for r in values})==len(values))
    for i,ref in enumerate(values):
        if path:
            from .project_plan_validation import reference,require
            reference(ref,f'{path}/{i}',verification.validate_record_ref,'observation')
        try:bound_observation(d,ref,outcome, cache=cache)
        except (ds.DraftError,OSError):
            if not path:raise
            require(False,f'{path}/{i}','reference','available observation in the accepted Outcome')


def validate_response(d,req,response,*,cache=None):
    verification.validate_review(response,'completion',verification.validate_record_ref)
    require(response['requestDigest']==req['requestDigest'],'/payload/requestDigest','request-current','current Completion request','COMPLETION_REVIEW_STALE')
    verification.validate_prior_response(response,req['priorTargets'],verification.validate_record_ref);target_refs(d,req,response,cache=cache)


def evidence(d,req,response,writer,clearing,*,operator_confirmation=None,cache=None):
    wanted=target_refs(d,req,response,cache=cache)
    facts=plan.resolve_verification_facts(d,[(r,impl.observation(d,r,defined=req['definitionObservations'],cache=cache)) for r in wanted.values() if r['kind']=='observation'],
        required_refs=req['implementation']['content']['implementation']['sourceRefs'],cache=cache)
    facts += [dict(ref=r,canonical=True,required=False,available=True,provenance='canonical',writer='Operator/native',problem=None) for r in wanted.values() if r['kind']!='observation']
    confirmation=dict(testIds=sorted(set(req['operatorConfirmation']['testIds'])|set((operator_confirmation or {}).get('testIds',[]))))
    actual={r['testId']:r for r in req['implementation']['content']['executedTests']}
    actual.update((r['testId'],r) for r in req['bcheck']['content'].get('verificationResults',[]))
    bound=verification.check_results(req['verificationConditions'],response.get('verificationResults',[]),'completion',actuals=list(actual.values()),
        actual_ref=req['subject']['implementationClaimRef'],validate_ref=verification.validate_record_ref,allowed_refs=list(wanted.values()),
        inherited=req['implementationVerification']['results'],evidence_facts=facts,reviewer=writer,author=req['bcheck']['writer'],operator_confirmation=confirmation)
    checked=verification.check_evidence(response.get('evidenceChecks',[]),facts,results=bound['results'],reviewer=writer)
    prior=verification.prior_issues(req['priorTargets'],response,req['verificationConditions'],bound,operator_confirmation=confirmation,evidence_facts=facts)
    issues=verification.review_issues(response,'completion',facts=facts,writer=writer) if response else []
    if clearing:
        gate(bound['reviewReady'] and checked['ready'] and prior['reviewReady'],'/verificationResults','current-and-prior-results','due evidence and prior closure','VERIFICATION_INCOMPLETE','reviewer')
        gate(not issues,'/review','independent-review','sufficient independent review','INDEPENDENT_OBSERVATION_REQUIRED' if any(x['reason']=='INDEPENDENT_OBSERVATION_REQUIRED' for x in issues) else 'COMPLETION_REVIEW_REQUIRED','reviewer')
    consumed={digest(r) for row in bound['results'] if not row.get('savedStageResult') for r in row.get('evidenceRefs',[])}
    consumed.update(digest(u['ref']) for u in verification.collect_refs(response,'completion',review=True))
    current=[f for f in facts if f.get('required') or digest(f['ref']) in consumed]
    return dict(verificationVersion=2,identityVersion=1,results=bound['results'],issues=bound['issues']+checked['issues']+prior['issues']+issues,
        priorClosure=prior,pendingOperatorTests=bound['pendingOperatorTests'],facts=facts,
        reviewReady=bound['reviewReady'] and checked['ready'] and prior['reviewReady'] and not issues,
        decisionReady=bound['ready'] and checked['ready'] and prior['ready'] and not issues,
        fingerprint=digest(dict(subject=req['subject'],conditions=req['verificationConditions'],results=bound['results'],facts=current)))


def bcheck_readiness(req,bound,confirmation=None):
    b=req['bcheck']['content'];issues=[];pending=[];confirmed=set((confirmation or {}).get('testIds',[]))
    eligible=set(bound['pendingOperatorTests'])|confirmed
    if b['verdict'] not in ('PASS','REVIEW_REQUIRED'):issues.append('negative-bcheck')
    if any(f['severity'] in ('blocker','material') for f in b.get('findings',[])):issues.append('major-finding')
    for row in req['acChecks']:
        if not row['reason'].strip():issues.append('unexplained-ac');continue
        if row['result']=='PASS':continue
        linked={c['testId'] for c in req['verificationConditions'] if c['performer']=='operator' and c['due']=='completion' and row['acId'] in c['derivedAcIds']}
        if row['result']=='NOT_RUN' and linked and linked<=eligible:
            if not linked<=confirmed:pending.append(row['acId'])
        else:issues.append('unfulfilled-ac')
    if b['verdict']=='REVIEW_REQUIRED' and not any(r['result']=='NOT_RUN' for r in req['acChecks']):issues.append('unexplained-review-required')
    return dict(reviewReady=not issues,decisionReady=not issues and not pending,pendingAcIds=pending,issues=issues)


def clearance(d,c,rid,registry,accepted=None,trace=None,*,operator_confirmation=None,cache=None):
    trace=trace if trace is not None else {};trace['stage']='bcheck';head=c['heads'].get(rid)
    gate(head,'/bcheckRef','bcheck-required','current B-check','NO_CURRENT_BCHECK','author',path_base='state')
    candidates=[r for r in c['records']['evaluation'] if read(d,c,r,cache=cache)['content']['bcheckRef']==head]
    trace['stage']='review';gate(candidates,'/evaluationRef','evaluation-required','independent Completion evaluation','COMPLETION_REVIEW_REQUIRED','reviewer',path_base='state')
    ref=candidates[-1];record=read(d,c,ref,cache=cache);req=request(d,c,rid,registry,before=ref,accepted=accepted,cache=cache)
    trace['bcheckBound']=True;response=record['content']['response'];validate_response(d,req,response,cache=cache)
    impl.active_writer(registry,req['bcheck']['writer'],'author');impl.active_writer(registry,record['writer'],'reviewer');design.reviewer(d,req,record['writer'],registry,response,True,cache=cache)
    bound=evidence(d,req,response,record['writer'],True,operator_confirmation=operator_confirmation,cache=cache)
    bc=bcheck_readiness(req,bound,operator_confirmation)
    gate(bc['reviewReady'],'/bcheck','bcheck-fulfillment','all AC satisfied except current operator-use wait','COMPLETION_BCHECK_REQUIRED','author',path_base='request')
    trace.update(bcheckDisplayPassed=True,bcheckPassed=True,reviewPassed=True,stage='decision',operatorPending=bool(bound['pendingOperatorTests']))
    gate(record['content']['evidenceFingerprint']==bound['fingerprint'],'/evidenceFingerprint','evidence-current','unchanged evaluated evidence','COMPLETION_REVIEW_STALE','reviewer')
    needed=set(bound['pendingOperatorTests']);assigned=set(impl.operator_check(req['operatorCheck'],req['verificationConditions'],'completion'))
    gate(needed<=assigned and all(x['steps'].strip() and x['expected'].strip() for x in req['operatorCheck']['items']),'/operatorCheck','operator-scenario','usable current operator scenario','COMPLETION_BCHECK_REQUIRED','author')
    req.update(reviewReadiness=bound['reviewReady'] and bc['reviewReady'],decisionReadiness=bound['decisionReady'] and bc['decisionReady'],
        pendingOperatorTests=bound['pendingOperatorTests'],pendingAcIds=bc['pendingAcIds'],priorClosure=bound['priorClosure'])
    return req,ref,response,bound['fingerprint']


def material(d,session,registry,req,ref,response,fingerprint,*,cache=None):
    auth,_=registry.load()
    return dict(identity=identity(d),expected=session,controlRevision=state(d,cache=cache)['controlRevision'],subject=req['subject'],subjectDigest=req['subjectDigest'],
        bcheckRef=req['bcheckRef'],evaluationRef=ref,authorizationRevision=auth['revision'],evidenceFingerprint=fingerprint,
        clearanceDigest=digest(dict(request=req['requestDigest'],evaluationRef=ref,evidenceFingerprint=fingerprint)),
        operatorCheck=req['operatorCheck'],operatorCheckDigest=digest(req['operatorCheck']),pendingOperatorTests=req['pendingOperatorTests'],pendingAcIds=req['pendingAcIds'],
        reviewReadiness=req['reviewReadiness'],decisionReadiness=req['decisionReadiness'],
        summary=dict(achievement=req['bcheck']['content']['summary'],review=response['review']['report'],limitations=req['bcheck']['content'].get('limitations',''),
            priorClosure=req['priorClosure'],acChecks=req['acChecks']))


@effect_guard
def preview(d,session,registry,rid, *, cache=None):
    c=state(d, cache=cache);req,ref,response,fingerprint=clearance(d,c,rid,registry, cache=cache)
    ds.need(req['subjectDigest'] not in c['decisions'],'COMPLETION_ALREADY_DECIDED')
    value=material(d,session,registry,req,ref,response,fingerprint, cache=cache)
    return dict(value,previewDigest=digest(value),operationId=str(uuid.uuid4()))


@effect_guard
@diagnosed('/previewDigest','exact-preview','current exact Completion preview and native confirmation','operator',path_base='arguments')
def confirm(d,session,registry,p,operator_confirmed,*,cache=None):
    ds.need(operator_confirmed is True,'INVALID_INPUT');c=state(d,cache=cache);ds.need(p['identity']==identity(d),'ROUTE_STALE')
    fp=digest(dict(previewDigest=p['previewDigest'],operatorConfirmed=True));prior=c['operations'].get(p['operationId'])
    if prior:
        ds.need(prior['writer']=='Operator/native' and prior['inputDigest']==fp,'OPERATION_CONFLICT');ds.effect_committed()
        return dict(resultRef=prior['resultRefs'][-1],resultRefs=prior['resultRefs'],replayed=True,historical=True)
    current=preview(d,session,registry,p['subject']['roundId'],cache=cache);ds.need(current['previewDigest']==p['previewDigest'],'NATIVE_PREVIEW_STALE')
    req,eref,response,_=clearance(d,c,p['subject']['roundId'],registry,cache=cache);byid={r['testId']:r for r in req['verificationConditions']}
    confirmation=dict(version=2,confirmed=True,source='Operator/native',subjectDigest=p['subjectDigest'],bcheckRef=p['bcheckRef'],evaluationRef=p['evaluationRef'],
        operatorCheckDigest=p['operatorCheckDigest'],testIds=sorted(p['pendingOperatorTests']),
        results=[dict(testId=k,result='PASS',conditionDigest=byid[k]['conditionDigest']) for k in sorted(p['pendingOperatorTests'])])
    final,_,_,_=clearance(d,c,p['subject']['roundId'],registry,operator_confirmation=confirmation,cache=cache)
    gate(final['decisionReadiness'],'/operatorConfirmation','decision-ready','current operator PASS and complete AC/prior closure','VERIFICATION_INCOMPLETE','operator')
    content={k:p[k] for k in ('subject','subjectDigest','bcheckRef','evaluationRef','clearanceDigest','evidenceFingerprint','summary')}
    content.update(operationId=p['operationId'],at=rev.now(),operatorConfirmation=confirmation,
        verificationFulfillment=dict(operatorResults=confirmation['results'],priorClosure=final['priorClosure'],pendingAcIds=final['pendingAcIds']))
    ref=save(d,c,'decision',content,'Operator/native',cache=cache);c['decisions'][p['subjectDigest']]=ref
    return publish_receipt(d,c,p['operationId'],'Operator/native',fp,[ref],cache=cache)


def next_step(value, trace, withdrawn=False):
    """One source for legacy nextAction and the presentation's current actor/stage."""
    if value['completedCurrent']:
        return 'decision','none','complete: retained decision'
    if (value.get('retainedDecision') or {}).get('status')=='assessment-only':
        return 'decision','strategy','strategy: analyze current Matrix gaps and decide whether another Outcome is needed; historical COMPLETE retained'
    if value['ready']:
        return 'decision','Operator','Operator: confirm Completion'
    primary=value.get('problemDetails',{}).get('issues',[])
    if primary and primary[0].get('nextActor')=='operator':
        return trace.get('stage','actual'),'operator',value['nextAction']
    if withdrawn:
        return 'bcheck','author','author: resubmit withdrawn B-check'
    if trace.get('bcheckBound') and not trace.get('bcheckDisplayPassed') and value.get('problem')!='COMPLETION_REVIEW_REQUIRED':
        return 'bcheck','author','author: repair B-check findings and resubmit'
    if trace.get('bindingProblem')=='COMPLETION_SUBJECT_STALE':
        return 'bcheck','author','author: submit B-check for the current subject'
    if trace.get('bindingProblem'):
        return 'bcheck','author','author: inspect B-check binding and author qualification; resolve the reported problem before resubmission'
    problem=value.get('problem')
    if problem=='COMPLETION_COVERAGE_REQUIRED':
        return 'review','reviewer','reviewer: resolve coverage diagnostics; saved evaluation is retained'
    if problem=='NO_CURRENT_BCHECK':
        return 'bcheck','author','author: submit B-check'
    if problem=='COMPLETION_REVIEW_REQUIRED' and not value.get('evaluationRef'):
        return 'review','reviewer','reviewer: independent Completion review'
    rows=value.get('problemDetails',{}).get('issues',[])
    if rows:
        row=rows[0]
        return trace.get('stage','actual'),row.get('nextActor','author'),value.get('nextAction',row['condition'])
    return trace.get('stage','actual'),'author/reviewer','author/reviewer: repair basis, findings or evidence and re-evaluate'


def presentation(d,c,value,trace, *, cache=None):
    subject=value.get('subject'); head=value.get('bcheckRef')
    problem=value.get('problem'); issue=[dict(code=problem,reason=value.get('problemMessage',problem))] if problem else []
    stages={}
    refs=dict(actual=subject.get('implementationClaimRef') if subject else None,
              bcheck=head,review=value.get('evaluationRef'),decision=value.get('decisionRef'))
    for stage,ref in refs.items():
        stages[stage]=dict(availability='present' if ref else 'absent',currentness='unknown',
                           recordRef=ref,storedVerdict=None,issues=[],nextActor=None)
    actual=stages['actual']; actual['currentness']='current' if subject else 'unknown'
    if not subject:
        actual.update(availability='absent' if problem=='COMPLETION_IMPLEMENTATION_REQUIRED' else 'unavailable',issues=issue)
    b=stages['bcheck']; b['withdrawn']=bool(head and head in c['withdrawn'])
    if head and value.get('bcheck'):
        content=value['bcheck']['content'];b['storedVerdict']=content['verdict']
        b['currentness']=('stale' if b['withdrawn'] or trace.get('bindingProblem')=='COMPLETION_SUBJECT_STALE' else
                          'current' if trace.get('bcheckBound') else 'unknown')
        if b['withdrawn']:b['issues'].append(dict(code='BCHECK_WITHDRAWN',reason='B-checkは撤回済みです'))
        if trace.get('bcheckBound') and not trace.get('bcheckDisplayPassed') and content['verdict']=='PASS':
            b['issues'].append(dict(code='COMPLETION_BCHECK_REQUIRED',reason='AC判定または重大所見を確認してください'))
    elif head:
        b.update(availability='unavailable',issues=issue)
    else:b['currentness']='not-applicable'
    review=stages['review'];evaluation=value.get('evaluation')
    if evaluation:
        rows=evaluation['content']['response']['ruleResults']
        review['storedVerdict']='FAIL' if any(r['verdict']=='FAIL' for r in rows) else 'REVIEW_REQUIRED' if len(rows)!=5 or any(r['verdict']!='PASS' for r in rows) else 'PASS'
        review['currentness']='current' if trace.get('reviewPassed') else 'stale' if b['currentness']=='stale' or problem in ('COMPLETION_REVIEW_STALE','COMPLETION_SUBJECT_STALE') else 'unknown'
    else:review['currentness']='not-applicable'
    decision=stages['decision'];decision['currentness']='current' if value['completedCurrent'] else 'stale' if decision['recordRef'] else 'not-applicable'
    retained=value.get('retainedDecision')
    if retained and retained.get('decisionRef'):
        decision.update(availability='present',recordRef=retained['decisionRef'],
                        currentness='current' if value['completedCurrent'] else 'historical',
                        issues=[dict(code='RETAINED_COMPLETION',reason=retained['explanation'])])
    rules=plan.rules();rule_ref=(value.get('bcheck',{}).get('content',{}).get('subject',{}) or subject or {}).get('ruleSetRef')
    matched=rule_ref=={k:rules[k] for k in ('id','revision','digest')}
    rule_set=rules if matched else None
    if rule_ref and not matched:
        review['issues'].append(dict(code='RULE_SET_MISMATCH',reason='評価対象のRule Setと同梱原文のid・revision・digestが一致しません'))
        review['currentness']='stale'
    active,actor,action=next_step(value,trace,b['withdrawn']);value['nextAction']=action
    if value['completedCurrent']:active=None
    if active:
        stages[active]['nextActor']=actor
        if issue:stages[active]['issues']+=issue
    return dict(version=1,context=dict(identity=identity(d),outcomeRef=subject.get('outcomeRef') if subject else None,
                roundId=value['roundId'],subjectDigest=value.get('subjectDigest')),activeStage=active,stages=stages,ruleSet=rule_set)


def retained_decision(d,c,rid,registry,completed_current=False, *, cache=None):
    """Historical display only. Never supplies accepted_basis or write clearance."""
    head=c['heads'].get(rid)
    result=None
    try:
        candidates=[]
        for key,ref in c['decisions'].items():
            record=read(d,c,ref,'decision', cache=cache);content=record['content'];subject=content['subject']
            ds.need(key==digest(subject)==content['subjectDigest'],'COMPLETION_SUBJECT_STALE')
            if subject['roundId']==rid and content['bcheckRef']==head:
                candidates.append((ref,record))
        if len(candidates)!=1:return None
        ref,record=candidates[0];content=record['content'];subject=content['subject']
        b=read(d,c,head,'bcheck', cache=cache);evaluation=read(d,c,content['evaluationRef'],'evaluation', cache=cache)
        ds.need(subject['identity']==identity(d) and b['content']['subject']==subject
                and b['content']['subjectDigest']==digest(subject)
                and evaluation['content']['bcheckRef']==head
                and evaluation['content']['subjectDigest']==digest(subject),'COMPLETION_SUBJECT_STALE')
        ic=impl.state(d, cache=cache);dc=design.state(d, cache=cache);pc=plan.state(d, cache=cache)
        claim=impl.read(d,ic,subject['implementationClaimRef'],'claim', cache=cache)
        admission=impl.read(d,ic,subject['implementationAdmissionRef'],'admission', cache=cache)['content']
        approval=impl.read(d,ic,subject['implementationApprovalRef'],'approval', cache=cache)['content']
        implementation_evaluation=impl.read(d,ic,subject['implementationEvaluationRef'],'evaluation', cache=cache)
        prop=design.read(d,dc,subject['designProposalRef'],'proposal', cache=cache)['content']
        da=design.read(d,dc,subject['designApprovalRef'],'approval', cache=cache)['content']
        binding=design.read(d,dc,subject['bindingRef'],'binding', cache=cache)['content']
        fixed_record=plan.load(d,subject['fixedPlanRef'], cache=cache);fixed=fixed_record['content']['request']
        ds.need(all(admission[k]==approval[k] for k in ('basis','claimRef','evaluationRef'))
                and approval['admissionRef']==subject['implementationAdmissionRef']
                and approval['claimRef']==subject['implementationClaimRef']
                and approval['evaluationRef']==subject['implementationEvaluationRef']
                and implementation_evaluation['content']['claimRef']==subject['implementationClaimRef']
                and claim['content']['basis']==approval['basis']
                and da['proposalRef']==subject['designProposalRef']
                and binding['approvedRef']==subject['designApprovalRef']
                and prop['fixedPlanRef']==subject['fixedPlanRef'],'COMPLETION_SUBJECT_STALE')
        expected_subject=dict(identity=identity(d),**{k:v for k,v in approval['basis'].items() if k!='ruleSetDigest'},
                implementationClaimRef=approval['claimRef'],implementationEvaluationRef=approval['evaluationRef'],
                implementationAdmissionRef=subject['implementationAdmissionRef'],implementationApprovalRef=subject['implementationApprovalRef'],
                ruleSetRef=subject['ruleSetRef'])
        ds.need(expected_subject==subject,'COMPLETION_SUBJECT_STALE')
        result=dict(decisionRef=ref,subject=subject,subjectDigest=digest(subject),recordedAt=record['at'],
                    status='current' if completed_current else 'unknown',differences=[],
                    explanation='当時の完了決定を保持しています。現在の承認効果とは別です。')
        from .project_saved_decision import completion as saved_completion
        saved_completion(d,c,ref,cache=cache)
        if completed_current or registry is None:return result
    except (ds.DraftError,OSError,KeyError,TypeError) as exc:
        missing=dict(decisionRef=None,status='record-unavailable',explanation='完了履歴の参照chainを確認できません。既存historyで確認してください。')
        project_problem(missing,exc,'completion')
        return missing
    try:
        from . import project_decisions as decisions
        state=rev.current(d);outcome=decisions.decisions(state)['currentOutcome']
        ds.need(outcome and outcome['status']=='ACTIVE','OUTCOME_NOT_CURRENT')
        ds.need(subject['outcomeRef']==dict(id=outcome['id'],revision=outcome['revision'],
                acceptedBasisDigest=digest(outcome['acceptedBasis']),contentDigest=digest(outcome)),'OUTCOME_NOT_CURRENT')
        base=outcome['acceptedBasis'];decisions.validate_base(base);decisions.verify_evidence(d,state)
        ds.need(base['definitionDigest']==ds.digest(state['source'])
                and base['bindingRevision']==state['assessments']['bindingRevision'],'BASIS_STALE')
        changed=[]
        for index,cell in enumerate(base['cells']):
            current=decisions.cell_ref(state,cell['key'])
            ds.need(all(cell[k]==current[k] for k in cell if k!='assessmentRevision'),'CELL_STALE')
            if cell['assessmentRevision']!=current['assessmentRevision']:
                changed.append(dict(path='/acceptedBasis/cells/'+str(index)+'/assessmentRevision',
                                    cellKey=cell['key'],before=cell['assessmentRevision'],after=current['assessmentRevision']))
        ds.need(changed,'BASIS_NOT_ASSESSMENT_ONLY')
        current_evidence=decisions.evidence(state,base['cells'])
        if base['evidenceDigests']!=current_evidence:
            changed.append(dict(path='/acceptedBasis/evidenceDigests',before=base['evidenceDigests'],after=current_evidence))
        # Current stage pointers must agree; saved judgments name exact reviews.
        ds.need(pc['fixedRef']==subject['fixedPlanRef'] and fixed['proposalRef'] not in pc['withdrawn']
                and dc['approved']==subject['designApprovalRef'] and subject['designProposalRef'] not in dc['withdrawn'] and dc['rounds'].get(rid)==subject['bindingRef']
                and ic['heads'].get(rid)==subject['implementationClaimRef']
                and subject['implementationClaimRef'] not in ic['withdrawn']
                and ic['decisions'].get(rid)==dict(admissionRef=subject['implementationAdmissionRef'],approvalRef=subject['implementationApprovalRef']),
                'COMPLETION_SUBJECT_STALE')
        from .project_saved_decision import completion as saved_completion
        saved_completion(d,c,ref,cache=cache)
        result.update(status='assessment-only',differences=changed,
                      explanation='当時の完了決定あり／評価更新後の基礎です。現在のGap分析・次Outcome判断へ進んでください。')
    except (ds.DraftError,OSError,KeyError,TypeError) as exc:
        result.update(status='unknown',problem=getattr(exc,'code','COMPLETION_HISTORY_UNAVAILABLE'),
                      explanation='完了履歴は保持されていますが、現在との差分を評価更新だけと断定できません。')
        project_problem(result,exc,'completion')
    return result


def view(d,session,context,registry,rid, *, cache=None):
    c=state(d, cache=cache);head=c['heads'].get(rid)
    value=dict(roundId=rid,completionExpected=expected(d,session,c,rid,context, cache=cache),bcheckRef=head,
               evaluationRef=None,decisionRef=None,ready=False,completedCurrent=False,
               nextAction='author: submit B-check',historyDecisions=list(c['decisions'].values()))
    trace=dict(stage='actual')
    try:
        if head:
            trace['stage']='bcheck';value['bcheck']=read(d,c,head, cache=cache)
        evaluations=[r for r in c['records']['evaluation'] if read(d,c,r, cache=cache)['content']['bcheckRef']==head]
        if evaluations:
            value['evaluationRef']=evaluations[-1];value['evaluation']=read(d,c,evaluations[-1], cache=cache)
        trace['stage']='actual'
        accepted=accepted_basis(d,rid,registry, cache=cache);subject=accepted[0];value['subject']=subject;value['subjectDigest']=digest(subject)
        value['priorFindings']=prior_findings(d,c,subject, cache=cache)
        value['sourceDigest']=digest(dict(subject=subject,priorFindings=value['priorFindings']))
        trace['stage']='bcheck'
        saved=c['decisions'].get(digest(subject))
        if saved:
            from .project_saved_decision import completion as saved_completion,dependencies
            decision=saved_completion(d,c,saved,cache=cache)
            ds.need(decision['bcheckRef']==head and head not in c['withdrawn'],'COMPLETION_SUBJECT_STALE')
            value.update(decisionRef=saved,decision=read(d,c,saved,cache=cache),completedCurrent=True,
                evaluationRef=decision['evaluationRef'],evaluation=read(d,c,decision['evaluationRef'],cache=cache),
                reviewReadiness=False,decisionReadiness=False,pendingOperatorTests=[],pendingAcIds=[])
            trace.update(bcheckBound=True,bcheckDisplayPassed=True,reviewPassed=True)
            facts=plan.resolve_verification_facts(d,[(r,impl.observation(d,r,cache=cache)) for r in accepted[3]['content']['implementation']['sourceRefs']],cache=cache)
            value['currentDependencyState']=dependencies(facts)
        else:
            if head and head not in c['withdrawn']:
                try:
                    bound=bound_bcheck(d,c,rid,registry,accepted,cache=cache)
                    trace['bcheckBound']=True;trace['bcheckDisplayPassed']=bcheck_passes(bound[1]['content'])
                except ds.DraftError as exc:
                    trace['bindingProblem']=exc.code;raise
            req,ref,response,fp=clearance(d,c,rid,registry,accepted,trace,cache=cache)
            value.update(evaluationRef=ref,evaluation=read(d,c,ref,cache=cache),reviewReadiness=req['reviewReadiness'],decisionReadiness=req['decisionReadiness'],pendingOperatorTests=req['pendingOperatorTests'],pendingAcIds=req['pendingAcIds'],ready=True)
            value['approvalDetails']=material(d,session,registry,req,ref,response,fp,cache=cache)
            value['previewDigest']=digest(value['approvalDetails'])
    except (ds.DraftError,OSError) as exc:
        value['problem']=getattr(exc,'code','EVIDENCE_UNAVAILABLE');value['problemMessage']=getattr(exc,'code','Evidence unavailable; cause not determined')
        value['affectedRuleIds']=list(plan.structure.RULES)
        project_problem(value,exc,'completion')
    value['retainedDecision']=retained_decision(d,c,rid,registry,value['completedCurrent'], cache=cache)
    value['presentation']=presentation(d,c,value,trace, cache=cache)
    return value


@effect_guard
def operate(d,session,op,args,context,registry,cancelled=None, *, cache=None):
    ds.need(holds_lock(d.lockpath),'LOCK_REQUIRED');c=state(d, cache=cache)
    rid=args['expected']['roundId'] if op in WRITES else args['roundId'];ds.uid(rid)
    if op=='completion_read':
        value=view(d,session,context,registry,rid, cache=cache)
        if 'operationId' in args:value['receipt']=c['operations'].get(args['operationId'])
        if 'readView' in args:
            from .project_completion_read import project
            return project(value,args['readView'],args.get('readPage'))
        if 'readPage' in args:return page(value,args['readPage'])
        if MCP_READ.get() and len(ds.encode(value))>8192:
            from .project_diagnostics import metadata
            return dict(metadata(value),completionExpected=value['completionExpected'],bcheckRef=value['bcheckRef'],ready=value['ready'],completedCurrent=value['completedCurrent'],nextAction=value['nextAction'],page=page(value)['page'],receipt=value.get('receipt'),retainedDecision=value.get('retainedDecision'))
        return value
    if op in ('completion_history','completion_resolve'):
        def target(record):
            content=record['content']
            return content['subject'] if 'subject' in content else read(d,c,content['bcheckRef'], cache=cache)['content']['subject']
        if op=='completion_resolve':
            value=read(d,c,args['reference'], cache=cache);ds.need(target(value)['roundId']==rid,'ROUTE_STALE')
            if 'readView' in args:
                from .project_completion_read import project
                return project(value,args['readView'],args.get('readPage'))
            return page(value,args.get('readPage')) if MCP_READ.get() or 'readPage' in args else value
        items=[r for kind in KINDS for r in c['records'][kind] if target(read(d,c,r, cache=cache))['roundId']==rid]
        from .project_completion_read import history
        return history(items,args,'completion')
    if op=='completion_review_request':
        value=request(d,c,rid,registry, cache=cache)
        if 'readView' in args:
            from .project_completion_read import project
            return project(value,args['readView'],args.get('readPage'))
        return page(value,args.get('readPage'),request=True) if MCP_READ.get() or 'readPage' in args else value
    ds.need(op in WRITES and context is not None,'UNAUTHENTICATED')
    writer=registry.verify(context,op);oid=args['operationId'];ds.uid(oid)
    from .project_file_input import fingerprint_body, materialize
    fp=digest(dict(operation=op,**fingerprint_body(args),writer=writer,roundId=rid));prior=c['operations'].get(oid)
    if prior:
        ds.need(prior['writer']==lineage.key(writer) and prior['inputDigest']==fp,'OPERATION_CONFLICT')
        ds.effect_committed()
        return dict(resultRef=prior['resultRefs'][-1],resultRefs=prior['resultRefs'],replayed=True)
    ds.need(args['expected']==expected(d,session,c,rid,context, cache=cache),'STALE');args=materialize(op,args);payload=args['payload']
    if op=='completion_submit':
        # Keep the original wire fingerprint/replay contract. Infer only after CAS,
        # from the same accepted basis used by build; never mutate caller input.
        payload = copy.deepcopy(payload)
        basis = accepted_basis(d, rid, registry, cache=cache)
        content=build(d,c,rid,payload,writer,registry,basis, cache=cache);ref=save(d,c,'bcheck',content,writer,c['heads'].get(rid), cache=cache);c['heads'][rid]=ref
    elif op=='completion_withdraw':
        ds.exact(payload,('bcheckRef','reason'));plan.detail(payload['reason']);head=c['heads'].get(rid)
        ds.need(head==payload['bcheckRef'] and head not in c['withdrawn'],'NO_CURRENT_BCHECK')
        record=read(d,c,head, cache=cache);ds.need(lineage.key(record['writer'])==lineage.key(writer),'ROLE_DENIED')
        ds.need(record['content']['subjectDigest'] not in c['decisions'],'COMPLETION_ALREADY_DECIDED')
        c['withdrawn'].append(head);ref=save(d,c,'withdrawal',payload,writer, cache=cache)
    else:
        req=request(d,c,rid,registry, cache=cache);ds.need(req['subjectDigest'] not in c['decisions'],'COMPLETION_ALREADY_DECIDED')
        validate_response(d,req,payload, cache=cache);impl.active_writer(registry,writer,'reviewer')
        design.reviewer(d,req,writer,registry,payload,False, cache=cache);fp_evidence=evidence(d,req,payload,writer,False, cache=cache)
        from .project_cross_installation import bound_assurance
        ref=save(d,c,'evaluation',dict(bcheckRef=req['bcheckRef'],subjectDigest=req['subjectDigest'],requestDigest=req['requestDigest'],independenceAssurance=bound_assurance(req,registry,payload,writer),
                  response=payload,priorScope=req['priorTargets'],evaluator=writer,authorizationRevision=writer['authorizationRevision'],
                  verificationVersion=2,verificationBinding=fp_evidence,evidenceFingerprint=fp_evidence['fingerprint']),writer, cache=cache)
    return publish_receipt(d,c,oid,lineage.key(writer),fp,[ref],cancelled, cache=cache)

