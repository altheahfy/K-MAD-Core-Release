"""Project-local Implementation claims/reviews; only private native confirm admits.

No Completion owner or implicit authority from an evaluator PASS. Evidence bytes
and attributed reviewer execution observations intentionally have different checks.
"""
import copy
from .project_plan_validation import text as diagnostic_text
from .project_plan_validation import diagnostic_field
from .project_plan_validation import gate, diagnosed, problem as project_problem
import uuid
from pathlib import Path

from . import draft_store as ds, project_execution as plan, project_design as design
from . import project_revision as rev, project_lineage as lineage, project_attribution as attribution
from .plan_governance import digest
from .project_document import publish, validate_document, holds_lock
from .project_plan_read import page, MCP_READ
from .project_source_scan import effect_guard
from .validation import is_utc_timestamp
from .project_plan_validation import require
from . import project_verification as verification

KINDS = ('claim', 'evaluation', 'admission', 'approval', 'withdrawal')
METHODS = ('ui', 'direct-effect', 'independent-demonstration')
WRITES = frozenset(('implementation_submit', 'implementation_withdraw', 'implementation_evaluate'))
identity = plan.identity


def input_payload(operation):
    from .project_protocol import obj,S,RECORD_REF,items,enum
    prose=dict(type='string',maxLength=1048576);refs=items(RECORD_REF,maxItems=1024,uniqueItems=True)
    if operation=='implementation_withdraw':return obj(dict(reason=prose))
    if operation=='implementation_evaluate':return verification.review_schema('implementation',RECORD_REF)
    test=obj(dict(testId=S,result=enum(*verification.RESULTS),reason=prose,evidenceRefs=refs,
        performedAt=dict(type='string',format='date-time'),applicabilityDecision=verification.decision_schema(RECORD_REF)),['testId','result','reason'])
    return obj(dict(verificationVersion=dict(const=2),actual=prose,implementation=obj(dict(summary=prose,sourceRefs=refs)),
        executedTests=items(test,maxItems=1024),coverage=items(obj(dict(designActionId=S,implementationRefs=refs,
            testIds=items(S,maxItems=1024,uniqueItems=True),reason=prose),['designActionId','implementationRefs','testIds']),maxItems=1024),
        limits=prose,adoptedContributions=items(obj(dict(participant=S,sourceRef=RECORD_REF,section=S))),operatorCheck=operator_schema()),
        ['verificationVersion','actual','implementation','executedTests','coverage'])


def operator_schema():
    from .project_protocol import obj,S,items
    prose=dict(type='string',maxLength=1048576)
    return obj(dict(items=items(obj(dict(testIds=items(S,maxItems=1024,uniqueItems=True),steps=prose,expected=prose)),maxItems=1024)))


def empty():
    return dict(version=1, controlRevision=0, heads={}, records={k: [] for k in KINDS},
                withdrawn=[], decisions={}, operations={})


def state(d, *, cache=None):
    return copy.deepcopy(d.document.get('implementation', empty()))


def reference(ref):
    ds.exact(ref, ('kind', 'id', 'revision', 'digest'))
    ds.need(ref['kind'] in KINDS, 'IMPLEMENTATION_REFERENCE_INVALID')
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
        ds.uid(rid); ds.need(ref in c['records']['claim'])
    for ref in c['withdrawn']: ds.need(ref in c['records']['claim'])
    for rid, pair in c['decisions'].items():
        ds.uid(rid); ds.exact(pair, ('admissionRef','approvalRef'))
        ds.need(pair['admissionRef'] in c['records']['admission'] and pair['approvalRef'] in c['records']['approval'])
    for oid, receipt in c['operations'].items():
        ds.uid(oid); ds.exact(receipt, ('writer','inputDigest','resultRefs'))
        rev.hexhash(receipt['inputDigest']); ds.need(type(receipt['resultRefs']) is list and receipt['resultRefs'])
        for ref in receipt['resultRefs']: ds.need(ref in c['records'][ref['kind']])


def read(d, c, ref, kind=None, *, cache=None):
    reference(ref)
    ds.need(ref in c['records'][ref['kind']] and (kind is None or ref['kind'] == kind), 'UNKNOWN_IMPLEMENTATION_REFERENCE')
    record = rev.load_blob(d, 'evidence', ref['digest'],cache=cache)
    ds.need(record['kind'] == 'implementation-'+ref['kind'] and record['id'] == ref['id']
            and record['revision'] == ref['revision'] and record['identity'] == identity(d), 'IMPLEMENTATION_REFERENCE_MISMATCH')
    return record


def save(d, c, kind, content, writer, previous=None, *, cache=None):
    record = dict(kind='implementation-'+kind, id=previous['id'] if previous else str(uuid.uuid4()),
                  revision=previous['revision']+1 if previous else 1, identity=identity(d), writer=writer,
                  content=copy.deepcopy(content), previousRef=previous, at=rev.now())
    ref = dict(kind=kind,id=record['id'],revision=record['revision'],digest=rev.immutable(d,'evidence',record))
    c['records'][kind].append(ref)
    return ref


def publish_receipt(d, c, oid, writer, fingerprint, refs, cancelled=None, *, cache=None):
    ds.need(holds_lock(d.lockpath), 'LOCK_REQUIRED')
    c['operations'][oid] = dict(writer=writer,inputDigest=fingerprint,resultRefs=refs)
    c['controlRevision'] += 1
    value = copy.deepcopy(d.document); value['implementation'] = c; value['documentRevision'] += 1
    publish(d.path, value, d.path.read_bytes(), validate_document,
            lambda: ds.need(cancelled is None or not cancelled.is_set(), 'CANCELLED'))
    d.document = value
    ds.effect_committed()
    return dict(resultRef=refs[-1],resultRefs=refs,replayed=False)


@diagnosed('/basis','implementation-basis-current','round binding matches current approved Design and FIX','author',path_base='request')
def basis(d, rid, registry, *, cache=None):
    ds.uid(rid); dc = design.state(d, cache=cache)
    binding_ref = dc['rounds'].get(rid)
    ds.need(binding_ref and dc['approved'], 'IMPLEMENTATION_BASIS_STALE')
    bound = design.read(d,dc,binding_ref,'binding', cache=cache)['content']
    ds.need(bound['approvedRef'] == dc['approved'], 'IMPLEMENTATION_BASIS_STALE')
    approval = design.read(d,dc,dc['approved'],'approval', cache=cache)['content']
    ds.need(approval['proposalRef'] == bound['proposalRef'] and approval['effectiveDigest'] == bound['effectiveDigest'], 'IMPLEMENTATION_BASIS_STALE')
    # Current verification consumption decides freshness; historical engines are not invoked.
    from .project_saved_decision import design as saved_design
    saved_design(d,dc,cache=cache)
    proposal = design.read(d,dc,bound['proposalRef'],'proposal', cache=cache)['content']
    fixed = design.fixed(d,proposal['fixedPlanRef'],registry, cache=cache)
    value = dict(outcomeRef=plan.authority(d, cache=cache),fixedPlanRef=proposal['fixedPlanRef'],
                 designApprovalRef=dc['approved'],designProposalRef=bound['proposalRef'],
                 effectiveDigest=bound['effectiveDigest'],bindingRef=binding_ref,roundId=rid,
                 ruleSetDigest=plan.rules()['digest'])
    return value, fixed, proposal


def expected(d, session, c, rid, context, *, cache=None):
    ds.uid(rid)
    return dict(session=session,controlRevision=c['controlRevision'],roundId=rid,
                bindingRef=design.state(d, cache=cache)['rounds'].get(rid),claimRef=c['heads'].get(rid),
                authorizationRevision=context.authorization_revision if context else None)


def observation(d, ref, *, defined=None, cache=None):
    verification.validate_record_ref(ref)
    if defined and ref['kind']=='observation' and ref['digest'] in defined:
        record=defined[ref['digest']];ds.need(record['identity']==identity(d),'IMPLEMENTATION_REFERENCE_MISMATCH')
        return record
    ds.need(ref['kind'] == 'observation' and ref in plan.state(d, cache=cache)['records']['observation'], 'IMPLEMENTATION_EVIDENCE_UNVERIFIED')
    record = plan.load(d,ref, cache=cache)
    ds.need(record['subject'] == plan.authority(d, cache=cache), 'IMPLEMENTATION_EVIDENCE_UNVERIFIED')
    return record


def refs(d, values, *, nonempty=False, path=None, cache=None):
    ds.need(type(values) is list and (values or not nonempty))
    ds.need(len({digest(r) for r in values}) == len(values))
    for i,ref in enumerate(values):
        if path:
            from .project_plan_validation import reference
            reference(ref,f'{path}/{i}',verification.validate_record_ref,'observation')
        try:observation(d,ref, cache=cache)
        except (ds.DraftError,OSError):
            if not path:raise
            require(False,f'{path}/{i}','reference','available observation for current Outcome; use the stage reader')


def texts(values):
    ds.need(type(values) is list)
    for v in values: plan.detail(v)





def operator_check(value,conditions,stage=None):
    from .project_plan_validation import exact
    exact(value,('items',),'/payload/operatorCheck');plan.structure.array(value['items'],'/payload/operatorCheck/items')
    known={r['testId'] for r in conditions if r['performer']=='operator' and (stage is None or r['due']==stage)};seen=set()
    for i,item in enumerate(value['items']):
        path=f'/payload/operatorCheck/items/{i}';exact(item,('testIds','steps','expected'),path)
        plan.structure.ids(item['testIds'],known,path+'/testIds')
        require(not seen.intersection(item['testIds']),path+'/testIds','unique','test assigned once');seen.update(item['testIds'])
        for k in ('steps','expected'):plan.structure.prose(item[k],path+'/'+k)
    return sorted(seen)


def operator_items(content,conditions,stage):
    needed={r['testId'] for r in conditions if r['performer']=='operator' and r['due']==stage}
    items=[]
    for row in content.get('operatorCheck',{}).get('items',[]):
        ids=sorted(set(row['testIds'])&needed)
        if ids:items.append(dict(row,testIds=ids))
    return dict(items=items)


def build(d,c,rid,payload,writer,registry,*,cache=None):
    from .project_plan_validation import exact
    exact(payload,('verificationVersion','actual','implementation','executedTests','coverage'),'/payload',('limits','adoptedContributions','operatorCheck'))
    require(type(payload['verificationVersion']) is int and payload['verificationVersion']==2,'/payload/verificationVersion','version','2')
    b,fixed,prop=basis(d,rid,registry,cache=cache);conditions=prop['verificationConditions'];byid={r['testId']:r for r in conditions}
    for k in ('actual','limits'):
        if k in payload:plan.structure.prose(payload[k],'/payload/'+k)
    exact(payload['implementation'],('summary','sourceRefs'),'/payload/implementation');plan.structure.prose(payload['implementation']['summary'],'/payload/implementation/summary')
    plan.structure.array(payload['executedTests'],'/payload/executedTests');seen=set()
    for i,t in enumerate(payload['executedTests']):
        p=f'/payload/executedTests/{i}';exact(t,('testId','result','reason'),p,('evidenceRefs','performedAt','applicabilityDecision'))
        require(t['testId'] in byid and t['testId'] not in seen,p+'/testId','membership','unique fixed test');seen.add(t['testId'])
        require(t['result'] in verification.RESULTS,p+'/result','enum','test result');plan.structure.prose(t['reason'],p+'/reason')
        if 'performedAt' in t:require(is_utc_timestamp(t['performedAt']),p+'/performedAt','timestamp','UTC timestamp')
        if 'applicabilityDecision' in t:verification.applicability_decision(t['applicabilityDecision'],p+'/applicabilityDecision',verification.validate_record_ref)
    plan.structure.array(payload['coverage'],'/payload/coverage');actions={a['id'] for a in prop['effective']['actions']};covered=set()
    for i,row in enumerate(payload['coverage']):
        p=f'/payload/coverage/{i}';exact(row,('designActionId','implementationRefs','testIds'),p,('reason',))
        require(row['designActionId'] in actions and row['designActionId'] not in covered,p+'/designActionId','membership','unique Design action');covered.add(row['designActionId'])
        plan.structure.ids(row['testIds'],set(byid),p+'/testIds')
        if 'reason' in row:plan.structure.prose(row['reason'],p+'/reason')
    if 'operatorCheck' in payload:operator_check(payload['operatorCheck'],conditions)
    uses=verification.collect_refs(payload,'implementation');contributors=set(prop['contributors'])|set(lineage.current(d)['contributors'])|{lineage.key(writer)}
    old=c['heads'].get(rid)
    if old:contributors.update(read(d,c,old,cache=cache)['content']['contributors'])
    for use in uses:
        refs(d,[use['ref']],path=use['paths'][0],cache=cache);obs=observation(d,use['ref'],cache=cache)
        if obs['content']['classification']=='substantive-contribution':contributors.add(lineage.key(obs['writer']))
    for item in payload.get('adoptedContributions',[]):
        ds.exact(item,('participant','sourceRef','section'));plan.structure.prose(item['section'],'/payload/adoptedContributions/section')
        lineage.validate(dict(contributors=[item['participant']],unknown=False));observation(d,item['sourceRef'],cache=cache);contributors.add(item['participant'])
    return dict(payload,verificationConditions=conditions,basis=b,basisDigest=digest(b),contributors=sorted(contributors))





def prior_scope(d,b,stage,before=None,*,cache=None):
    """Read existing immutable owners; no second findings ledger or writes."""
    from . import project_completion as comp
    ic=state(d,cache=cache);cc=comp.state(d,cache=cache);dc=design.state(d,cache=cache)
    cutoff=None
    if before:
        recorded=comp.read(d,cc,before,cache=cache) if stage=='completion' else read(d,ic,before,cache=cache)
        if 'priorScope' in recorded['content']:return copy.deepcopy(recorded['content']['priorScope'])
        cutoff=recorded['at']
    from .project_cross_installation import prior_issues
    rows=prior_issues(d,cache=cache)
    def include(ref,record,content,conditions,source_stage,oldbasis):
        if ref==before or cutoff and record['at']>=cutoff:return
        if oldbasis.get('outcomeRef')!=b['outcomeRef']:return
        replaced=oldbasis.get('fixedPlanRef')!=b['fixedPlanRef'] or bool(oldbasis.get('designApprovalRef') and oldbasis.get('designApprovalRef')!=b['designApprovalRef'])
        targets=verification.prior_targets(ref,content,source_stage,conditions=conditions,superseded=replaced)
        for row in targets:
            row['sourceStage']=source_stage
            row['operatorSameClaim']=oldbasis.get('implementationClaimRef')==b.get('implementationClaimRef') and bool(b.get('implementationClaimRef'))
        rows.extend(targets)
    pc=plan.state(d,cache=cache)
    for ref in pc['records']['evaluation']:
        r=plan.load(d,ref,cache=cache);proposal=plan.load(d,r['subject'],cache=cache);structure=proposal['content']['payload']['structure']
        conditions=verification.normalize_conditions(structure) if structure.get('contractVersion')==5 else r['content'].get('verificationConditions',[])
        oldfixed=next((f for f in pc['records'].get('fix',[]) if plan.load(d,f,cache=cache)['content']['request']['proposalRef']==r['subject']),None)
        if not conditions and oldfixed:conditions=plan.load(d,oldfixed,cache=cache)['content']['request'].get('verificationConditions',[])
        include(ref,r,r['content'],conditions,'plan-review',dict(outcomeRef=proposal['subject'],fixedPlanRef=oldfixed))
    for ref in dc['records']['evaluation']:
        r=design.read(d,dc,ref,cache=cache);x=r['content'];prop=design.read(d,dc,x['proposalRef'],cache=cache)['content']
        approval=next((a for a in dc['records']['approval'] if design.read(d,dc,a,cache=cache)['content']['proposalRef']==x['proposalRef']),None)
        include(ref,r,dict(x['response'],verificationBinding=x.get('verificationBinding',{})),prop.get('verificationConditions',[]),'design-review',
            dict(outcomeRef=prop['outcome'],fixedPlanRef=prop['fixedPlanRef'],designApprovalRef=approval))
    # A person's reported failure is saved in the author's Actual even when no
    # reviewer evaluated that failed claim. Replacing it must not erase the result.
    current_claim_ref=b.get('implementationClaimRef') or ic['heads'].get(b.get('roundId'))
    for ref in ic['records']['claim']:
        if ref==current_claim_ref:continue
        r=read(d,ic,ref,cache=cache);claim=r['content']
        include(ref,r,dict(verificationResults=claim.get('executedTests',[])),claim.get('verificationConditions',[]),
            'implementation',dict(claim['basis'],implementationClaimRef=ref))
    for ref in ic['records']['evaluation']:
        r=read(d,ic,ref,cache=cache);x=r['content'];claim=read(d,ic,x['claimRef'],cache=cache)['content']
        include(ref,r,dict(x['response'],verificationBinding=x.get('verificationBinding',{})),claim.get('verificationConditions',[]),'implementation',dict(claim['basis'],implementationClaimRef=x['claimRef']))
    for kind in ('evaluation','bcheck'):
        for ref in cc['records'][kind]:
            r=comp.read(d,cc,ref,cache=cache);x=r['content'];check=x if kind=='bcheck' else comp.read(d,cc,x['bcheckRef'],cache=cache)['content']
            prop=design.read(d,dc,check['subject']['designProposalRef'],cache=cache)['content']
            content=x if kind=='bcheck' else dict(x['response'],verificationBinding=x.get('verificationBinding',{}))
            include(ref,r,content,prop.get('verificationConditions',[]),'completion',check['subject'])
    # Approved prior dispositions can be cited once; only the same frozen basis is eligible.
    current_claim_ref=b.get('implementationClaimRef') or ic['heads'].get(b.get('roundId'))
    current_claim=read(d,ic,current_claim_ref,cache=cache)['content'] if current_claim_ref else None
    for approval_ref in ic['records']['approval']:
        record=read(d,ic,approval_ref,cache=cache);approved=record['content']
        if cutoff and record['at']>cutoff:continue
        if approved['basis'].get('outcomeRef')!=b['outcomeRef']:continue
        oldclaim=read(d,ic,approved['claimRef'],cache=cache)['content']
        same_basis=all(approved['basis'].get(k)==b.get(k) for k in ('fixedPlanRef','designApprovalRef','effectiveDigest','roundId'))
        same_sources=bool(current_claim and oldclaim.get('implementation',{}).get('sourceRefs')==current_claim.get('implementation',{}).get('sourceRefs'))
        oldevaluation=read(d,ic,approved['evaluationRef'],cache=cache)['content']
        facts=oldevaluation.get('verificationBinding',{}).get('facts',[]);oldfacts={digest(f['ref']):f for f in facts}
        fresh=[]
        if same_basis and same_sources:
            fresh=plan.resolve_verification_facts(d,[(r,observation(d,r,cache=cache)) for r in current_claim['implementation']['sourceRefs']],cache=cache)
        reusable=bool(same_basis and same_sources and fresh and all(f['available'] and oldfacts.get(digest(f['ref']),{}).get('sourceIdentity')==f.get('sourceIdentity') for f in fresh))
        for disposition in oldevaluation.get('response',{}).get('priorDispositions',[]):
            if disposition.get('status')!='RESOLVED':continue
            for row in rows:
                if row['target']==disposition['target']:row.update(resolvedBy=approved['evaluationRef'],resolutionApprovalRef=approval_ref,reuseCurrent=reusable)
        confirmation=approved.get('operatorConfirmation',{})
        if not confirmation.get('confirmed'):continue
        oldconditions={c['testId']:c for c in oldclaim.get('verificationConditions',[])}
        currentconditions={c['testId']:c for c in (current_claim or {}).get('verificationConditions',[])}
        for tid in confirmation.get('testIds',[]):
            oldcondition=oldconditions.get(tid);currentcondition=currentconditions.get(tid)
            if not oldcondition:continue
            scenario=lambda claim:next((r for r in claim.get('operatorCheck',{}).get('items',[]) if tid in r.get('testIds',[])),None)
            eligible=bool(reusable and currentcondition and currentcondition['conditionDigest']==oldcondition['conditionDigest'] and scenario(oldclaim)==scenario(current_claim))
            rows.append(dict(target=dict(kind='operator-result',recordRef=approval_ref,testId=tid),blocking=False,result='PASS',
                performer='operator',conditionDigest=oldcondition['conditionDigest'],resolvedBy=approved['evaluationRef'],reuseCurrent=eligible,
                originalClaimRef=approved['claimRef']))
    return list({digest(x['target']):x for x in rows}.values())


def request(d,c,rid,registry,before=None,*,cache=None):
    head=c['heads'].get(rid);gate(head and head not in c['withdrawn'],'/claimRef','current-claim','current non-withdrawn claim','NO_CURRENT_IMPLEMENTATION','author',path_base='state')
    record=read(d,c,head,'claim',cache=cache);content=record['content'];b,fixed,prop=basis(d,rid,registry,cache=cache)
    require(content.get('verificationVersion')==2,'/claim/content/verificationVersion','version','2','IMPLEMENTATION_MIGRATION_REQUIRED')
    ds.need(content['basis']==b and content['basisDigest']==digest(b),'IMPLEMENTATION_BASIS_STALE')
    prior=prior_scope(d,b,'implementation',before=before,cache=cache)
    value=dict(claimRef=head,claim=record,fixedPlanRef=b['fixedPlanRef'],fixedPlan=fixed,fixedRequest=fixed,
        designApprovalRef=b['designApprovalRef'],effectiveDesign=prop['effective'],bindingRef=b['bindingRef'],ruleSet=plan.rules(),
        lineage=lineage.merge(lineage.current(d),dict(contributors=content['contributors'],unknown=False)),
        attributionState=plan.state(d,cache=cache).get('attributionState'),priorTargets=prior,
        priorReviewRefs=list({digest(x['target']['recordRef']):x['target']['recordRef'] for x in prior}.values()),
        verificationVersion=2,structureContractVersion=5,dependencyContractVersion=4)
    dc=design.state(d,cache=cache);approved=design.read(d,dc,b['designApprovalRef'],cache=cache)['content']
    evaluated=design.read(d,dc,approved['evaluationRef'],cache=cache)['content']
    value.update(designVerification=evaluated.get('verificationBinding',{}).get('results',[]),definitionObservations=prop['localObservations'],
        verificationConditions=content['verificationConditions'],verificationState=dict(stage='implementation'),
        canonicalRefs=[head,b['fixedPlanRef'],b['designApprovalRef'],*value['priorReviewRefs'],*[x['resolvedBy'] for x in prior if x.get('resolvedBy')]])
    wanted=targets(d,value,{},cache=cache)
    value['evidenceFacts']=plan.resolve_verification_facts(d,[(r,observation(d,r,defined=value['definitionObservations'],cache=cache)) for r in wanted.values() if r['kind']=='observation'],cache=cache)
    from .project_cross_installation import instruction
    value['requestDigest']=digest({k:v for k,v in value.items() if k!='evidenceFacts'})
    value['crossInstallationGuidance']=instruction(value,registry.load()[0]['installationId'])
    return value


def validate_response(d,req,response,*,cache=None):
    verification.validate_review(response,'implementation',verification.validate_record_ref)
    require(response['requestDigest']==req['requestDigest'],'/payload/requestDigest','request-current','current implementation request','IMPLEMENTATION_REVIEW_STALE')
    verification.validate_prior_response(response,req['priorTargets'],verification.validate_record_ref)
    targets(d,req,response,cache=cache)


def active_writer(registry, writer, role):
    auth,_=registry.load(); p=auth['participants'].get(writer['participantId'])
    gate(writer['installationId']==auth['installationId'] and p and p['status']=='active' and p['role']==role
            and p['authorizationRevision']==writer['authorizationRevision']
            and p['credentialRevision']==writer['credentialRevision'],'/'+role,'qualification-current',
            'active matching '+role+' authorization and credential','REVIEWER_AUTH_STALE','operator',path_base='state')


def targets(d,req,response,*,cache=None):
    uses=verification.collect_refs(req['claim']['content'],'implementation')+verification.collect_refs(response,'implementation',review=True)
    known={digest(r):r for r in req.get('canonicalRefs',[])}
    refs=[u['ref'] for u in uses]+[r for row in req['designVerification'] for r in row.get('evidenceRefs',[])]
    for ref in refs:
        verification.validate_record_ref(ref)
        if ref['kind']=='observation':observation(d,ref,defined=req['definitionObservations'],cache=cache)
        else:require(digest(ref) in known,'/payload','membership','canonical reference in current request')
        known[digest(ref)]=ref
    return known


def evidence(d,req,response,writer,clearing,*,operator_confirmation=None,cache=None):
    wanted=targets(d,req,response,cache=cache)
    facts=plan.resolve_verification_facts(d,[(r,observation(d,r,defined=req['definitionObservations'],cache=cache)) for r in wanted.values() if r['kind']=='observation'],
        required_refs=req['claim']['content']['implementation']['sourceRefs'],cache=cache)
    facts += [dict(ref=r,canonical=True,required=False,available=True,provenance='canonical',writer='Operator/native',problem=None) for r in wanted.values() if r['kind']!='observation']
    reused=operator_reuse(d,req,response,cache=cache)
    confirmation=dict(testIds=sorted(set((operator_confirmation or {}).get('testIds',[]))|{x['testId'] for x in reused}))
    bound=verification.check_results(req['verificationConditions'],response.get('verificationResults',[]),'implementation',
        actuals=req['claim']['content']['executedTests'],actual_ref=req['claimRef'],validate_ref=verification.validate_record_ref,
        allowed_refs=list(wanted.values()),evidence_facts=facts,reviewer=writer,author=req['claim']['writer'],inherited=req['designVerification'],operator_confirmation=confirmation)
    checked=verification.check_evidence(response.get('evidenceChecks',[]),facts,results=bound['results'],reviewer=writer)
    prior=verification.prior_issues(req['priorTargets'],response,req['verificationConditions'],bound,operator_confirmation=confirmation,evidence_facts=facts)
    issues=verification.review_issues(response,'implementation',facts=facts,writer=writer) if response else []
    if clearing:
        gate(bound['reviewReady'] and checked['ready'] and prior['reviewReady'],'/verificationResults','current-and-prior-results','due evidence and prior closure','VERIFICATION_INCOMPLETE','reviewer')
        gate(not issues,'/review','independent-review','sufficient independent review','INDEPENDENT_OBSERVATION_REQUIRED' if any(x['reason']=='INDEPENDENT_OBSERVATION_REQUIRED' for x in issues) else 'IMPLEMENTATION_REVIEW_REQUIRED','reviewer')
    consumed={digest(r) for row in bound['results'] if not row.get('savedStageResult') for r in row.get('evidenceRefs',[])}
    consumed.update(digest(u['ref']) for u in verification.collect_refs(response,'implementation',review=True))
    current=[f for f in facts if f.get('required') or digest(f['ref']) in consumed]
    return dict(verificationVersion=2,identityVersion=1,results=bound['results'],issues=bound['issues']+checked['issues']+prior['issues']+issues,
        priorClosure=prior,pendingOperatorTests=bound['pendingOperatorTests'],reviewReady=bound['reviewReady'] and checked['ready'] and prior['reviewReady'] and not issues,
        decisionReady=bound['ready'] and checked['ready'] and prior['ready'] and not issues,facts=facts,
        fingerprint=digest(dict(conditions=req['verificationConditions'],results=bound['results'],facts=current)))


def dispositions(d,c,req,response,*,cache=None):
    verification.validate_prior_response(response,req['priorTargets'],verification.validate_record_ref)


def operator_reuse(d,req,response,*,cache=None):
    rows=[]
    for r in response.get('reuse',[]):
        if r['target']['kind']!='operator-result':continue
        target=next(x for x in req['priorTargets'] if x['target']==r['target'])
        require(target.get('reuseCurrent') and bool(r['reason'].strip()),'/payload/reuse','unchanged-use','same condition, basis, scenario and current source identity','OPERATOR_REUSE_STALE')
        rows.append(dict(testId=r['target']['testId'],approvalRef=r['target']['recordRef'],evaluationRef=target['resolvedBy'],claimRef=target['originalClaimRef'],conditionDigest=target['conditionDigest'],reason=r['reason']))
    return rows


def clearance(d,c,rid,registry,*,operator_confirmation=None,cache=None):
    head=c['heads'].get(rid);gate(head,'/claimRef','claim-required','current Implementation claim','NO_CURRENT_IMPLEMENTATION','author',path_base='state')
    candidates=[r for r in c['records']['evaluation'] if read(d,c,r,cache=cache)['content']['claimRef']==head]
    gate(candidates,'/evaluationRef','evaluation-required','independent evaluation','IMPLEMENTATION_REVIEW_REQUIRED','reviewer',path_base='state');ref=candidates[-1]
    record=read(d,c,ref,'evaluation',cache=cache);response=record['content']['response'];req=request(d,c,rid,registry,before=ref,cache=cache)
    validate_response(d,req,response,cache=cache);active_writer(registry,req['claim']['writer'],'author');active_writer(registry,record['writer'],'reviewer')
    design.reviewer(d,req,record['writer'],registry,response,True,cache=cache)
    claim=req['claim']['content'];covered={r['designActionId'] for r in claim['coverage'] if r['implementationRefs'] and r['testIds']}
    gate(covered=={a['id'] for a in req['effectiveDesign']['actions']},'/coverage','work-coverage','all Design work mapped to implementation and verification','IMPLEMENTATION_COVERAGE_REQUIRED','author')
    current=evidence(d,req,response,record['writer'],True,operator_confirmation=operator_confirmation,cache=cache)
    require(record['content'].get('verificationBinding',{}).get('fingerprint')==current['fingerprint'],
        '/evaluation/verificationBinding','current-source-identity','unchanged evaluated source identity','IMPLEMENTATION_EVIDENCE_STALE')
    needed=set(current['pendingOperatorTests'])
    check=operator_items(claim,req['verificationConditions'],'implementation')
    assigned=set(operator_check(check,req['verificationConditions'],'implementation'))
    gate(needed<=assigned and all(x['steps'].strip() and x['expected'].strip() for x in check['items']),
        '/operatorCheck','operator-scenario','usable scenario for pending operator conditions','IMPLEMENTATION_REVIEW_REQUIRED','author')
    req['reviewReadiness']=current['reviewReady'];req['decisionReadiness']=current['decisionReady'];req['priorClosure']=current['priorClosure'];req['pendingOperatorTests']=current['pendingOperatorTests']
    return req,ref,response


def preview_material(d,session,registry,req,ref,response,*,cache=None):
    c=state(d,cache=cache);record=read(d,c,ref,cache=cache);bound=evidence(d,req,response,record['writer'],True,cache=cache)
    check=operator_items(req['claim']['content'],req['verificationConditions'],'implementation')
    return dict(identity=identity(d),expected=session,controlRevision=c['controlRevision'],basis=req['claim']['content']['basis'],
        claimRef=req['claimRef'],evaluationRef=ref,evidenceFingerprint=bound['fingerprint'],operatorCheck=check,operatorCheckDigest=digest(check),
        operatorReuse=operator_reuse(d,req,response,cache=cache),pendingOperatorTests=bound['pendingOperatorTests'],
        reviewReadiness=bound['reviewReady'],decisionReadiness=bound['decisionReady'],summary=dict(actual=req['claim']['content']['actual'],
            limits=req['claim']['content'].get('limits',''),executedTests=req['claim']['content']['executedTests'],priorClosure=bound['priorClosure'],
            priorDispositions=response.get('priorDispositions',[]),reviewedScope=response['review']['report'],review=response['review'],
            technical=response['technical'],rules=response['ruleResults'],independence=response['lineageAssessment'],
            submittedAt=req['claim']['at'],submittedBy=req['claim']['writer'],reviewedAt=record['at'],reviewedBy=record['writer']))


@effect_guard
def preview(d, session, registry, rid, *, cache=None):
    c=state(d, cache=cache);req,ref,response=clearance(d,c,rid,registry, cache=cache)
    pair=c['decisions'].get(rid)
    ds.need(not pair or read(d,c,pair['approvalRef'], cache=cache)['content']['claimRef']!=req['claimRef'],'IMPLEMENTATION_ALREADY_APPROVED')
    value=preview_material(d,session,registry,req,ref,response, cache=cache)
    return dict(value,previewDigest=digest(value),operationId=str(uuid.uuid4()))


@effect_guard
@diagnosed('/previewDigest','exact-preview','current exact Implementation preview and native confirmation','operator',path_base='arguments')
def confirm(d,session,registry,p,operator_confirmed,*,cache=None):
    ds.need(operator_confirmed is True,'INVALID_INPUT');c=state(d,cache=cache)
    fp=digest(dict(previewDigest=p['previewDigest'],operatorConfirmed=True));prior=c['operations'].get(p['operationId'])
    if prior:
        ds.need(prior['writer']=='Operator/native' and prior['inputDigest']==fp,'OPERATION_CONFLICT');ds.effect_committed()
        return dict(resultRef=prior['resultRefs'][-1],resultRefs=prior['resultRefs'],replayed=True)
    current=preview(d,session,registry,p['basis']['roundId'],cache=cache);ds.need(current['previewDigest']==p['previewDigest'],'NATIVE_PREVIEW_STALE')
    req,eref,response=clearance(d,c,p['basis']['roundId'],registry,cache=cache)
    ids=sorted(set(p['pendingOperatorTests'])|{x['testId'] for x in p['operatorReuse']});byid={r['testId']:r for r in req['verificationConditions']}
    confirmation=dict(version=3,operatorCheckDigest=p['operatorCheckDigest'],testIds=sorted(ids),claimRef=p['claimRef'],
        evaluationRef=p['evaluationRef'],basisDigest=digest(p['basis']),confirmed=True,
        results=[dict(testId=k,result='PASS',conditionDigest=byid[k]['conditionDigest'],reused=any(x['testId']==k for x in p['operatorReuse'])) for k in sorted(ids)])
    bound=evidence(d,req,response,read(d,c,eref,cache=cache)['writer'],True,operator_confirmation=confirmation,cache=cache)
    gate(bound['decisionReady'],'/operatorConfirmation','decision-ready','current due conditions and prior closure satisfied','VERIFICATION_INCOMPLETE','operator')
    common=dict(basis=p['basis'],claimRef=p['claimRef'],evaluationRef=p['evaluationRef'],operatorConfirmation=confirmation,
        verificationFulfillment=dict(results=bound['results'],operatorResults=confirmation['results'],priorClosure=bound['priorClosure']))
    admitted=save(d,c,'admission',dict(common,evidenceFingerprint=p['evidenceFingerprint'],conditionVersion=6,authority='Operator/native'),'Operator/native',cache=cache)
    approved=save(d,c,'approval',dict(common,admissionRef=admitted),'Operator/native',cache=cache)
    c['decisions'][p['basis']['roundId']]=dict(admissionRef=admitted,approvalRef=approved)
    return publish_receipt(d,c,p['operationId'],'Operator/native',fp,[admitted,approved],cache=cache)


def view(d,session,context,registry,rid,*,cache=None):
    ds.uid(rid);c=state(d,cache=cache);head=c['heads'].get(rid);pair=c['decisions'].get(rid)
    value=dict(roundId=rid,rounds=list(design.state(d,cache=cache)['rounds']),implementationExpected=expected(d,session,c,rid,context,cache=cache),
        claimRef=head,evaluationRef=None,admissionRef=None,approvalRef=None,ready=False,current=False,approvedCurrent=False,
        reviewReadiness=False,decisionReadiness=False,nextAction='author: submit implementation',progress={})
    if not head:return value
    claim=read(d,c,head,cache=cache);value['progress']['submission']=dict(ref=head,at=claim['at'],writer=claim['writer'],actual=claim['content']['actual'],limits=claim['content'].get('limits',''),operatorCheck=claim['content'].get('operatorCheck'))
    if pair:
        for name in ('admission','approval'):
            ref=pair[name+'Ref'];record=read(d,c,ref,cache=cache);value[name+'Ref']=ref;value['progress'][name]=dict(ref=ref,at=record['at'],content=record['content'])
    evaluations=[r for r in c['records']['evaluation'] if read(d,c,r,cache=cache)['content']['claimRef']==head]
    if evaluations:
        record=read(d,c,evaluations[-1],cache=cache);response=record['content']['response'];value['evaluationRef']=evaluations[-1]
        value['progress']['evaluation']=dict(ref=evaluations[-1],at=record['at'],writer=record['writer'],technical=response['technical'],ruleResults=response['ruleResults'],reviewedScope=response.get('review',{}).get('report'),lineageAssessment=response['lineageAssessment'])
    try:
        approved=read(d,c,pair['approvalRef'],cache=cache)['content'] if pair else None
        if approved and approved['claimRef']==head:
            from .project_saved_decision import implementation as saved_implementation,dependencies
            saved_implementation(d,c,rid,registry,cache=cache)
            value.update(approvedCurrent=True,current=True,pendingOperatorTests=[],evaluationRef=approved['evaluationRef'])
            facts=plan.resolve_verification_facts(d,[(r,observation(d,r,cache=cache)) for r in claim['content']['implementation']['sourceRefs']],cache=cache)
            value['currentDependencyState']=dependencies(facts)
        else:
            req,ref,response=clearance(d,c,rid,registry,cache=cache);value.update(current=True,reviewReadiness=True,ready=True)
            material=preview_material(d,session,registry,req,ref,response,cache=cache)
            value.update(previewDigest=digest(material),approvalDetails=material,pendingOperatorTests=material['pendingOperatorTests'],decisionReadiness=material['decisionReadiness'])
        value['nextAction']='separate Completion process: saved exact references only' if value['approvedCurrent'] else 'Operator: inspect result and approve exact implementation'
    except (ds.DraftError,OSError) as exc:
        value['problem']=getattr(exc,'code','EVIDENCE_UNAVAILABLE');project_problem(value,exc,'implementation')
        if pair:project_problem(value,exc,'implementation',prefix='approvedProblem')
        value['nextAction']='reviewer: inspect current diagnostics and request repair only for implementation findings'
    return value


@effect_guard
def operate(d, session, op, args, context, registry, cancelled=None, *, cache=None):
    ds.need(holds_lock(d.lockpath),'LOCK_REQUIRED');c=state(d, cache=cache)
    rid=args['expected']['roundId'] if op in WRITES else args['roundId'];ds.uid(rid)
    if op=='implementation_read':
        value=view(d,session,context,registry,rid, cache=cache)
        if 'operationId' in args:ds.uid(args['operationId']);value['receipt']=c['operations'].get(args['operationId'])
        if 'readView' in args:
            from .project_completion_read import project
            return project(value,args['readView'],args.get('readPage'))
        if 'readPage' in args:return page(value,args['readPage'])
        if MCP_READ.get() and len(ds.encode(value))>8192:
            from .project_diagnostics import metadata
            return dict(metadata(value),implementationExpected=value['implementationExpected'],claimRef=value['claimRef'],
                        nextAction=value['nextAction'],ready=value['ready'],page=page(value)['page'],receipt=value.get('receipt'))
        return value
    if op=='implementation_resolve':
        value=read(d,c,args['reference'], cache=cache)
        # Every implementation record ultimately binds a round through claim/basis.
        content=value['content'];target=content if 'basis' in content else read(d,c,content['claimRef'], cache=cache)['content']
        ds.need(target['basis']['roundId']==rid,'ROUTE_STALE')
        if 'readView' in args:
            from .project_completion_read import project
            return project(value,args['readView'],args.get('readPage'))
        return page(value,args.get('readPage')) if MCP_READ.get() or 'readPage' in args else value
    if op=='implementation_history':
        items=[]
        for kind in KINDS:
            for ref in c['records'][kind]:
                content=read(d,c,ref, cache=cache)['content'];target=content if 'basis' in content else read(d,c,content['claimRef'], cache=cache)['content']
                if target['basis']['roundId']==rid:items.append(ref)
        from .project_completion_read import history
        return history(items,args,'implementation')
    if op=='implementation_review_request':
        value=request(d,c,rid,registry, cache=cache)
        return page(value,args.get('readPage'),request=True) if MCP_READ.get() or 'readPage' in args else value
    ds.need(op in WRITES and context is not None,'UNAUTHENTICATED')
    writer=registry.verify(context,op);oid=args['operationId'];ds.uid(oid)
    from .project_file_input import fingerprint_body, materialize
    fingerprint=digest(dict(operation=op,**fingerprint_body(args),writer=writer,roundId=rid))
    prior=c['operations'].get(oid)
    if prior:
        ds.need(prior['writer']==lineage.key(writer) and prior['inputDigest']==fingerprint,'OPERATION_CONFLICT')
        ds.effect_committed()
        return dict(resultRef=prior['resultRefs'][-1],resultRefs=prior['resultRefs'],replayed=True)
    ds.need(args['expected']==expected(d,session,c,rid,context, cache=cache),'STALE')
    args=materialize(op,args);payload=args['payload']
    if op=='implementation_submit':
        content=build(d,c,rid,payload,writer,registry, cache=cache);ref=save(d,c,'claim',content,writer,c['heads'].get(rid), cache=cache);c['heads'][rid]=ref
    elif op=='implementation_withdraw':
        ds.exact(payload,('reason',));plan.detail(payload['reason']);head=c['heads'].get(rid)
        ds.need(head and head not in c['withdrawn'],'NO_CURRENT_IMPLEMENTATION')
        pair=c['decisions'].get(rid)
        ds.need(not pair or read(d,c,pair['approvalRef'], cache=cache)['content']['claimRef']!=head,'IMPLEMENTATION_ALREADY_APPROVED')
        c['withdrawn'].append(head);ref=save(d,c,'withdrawal',dict(claimRef=head,reason=payload['reason']),writer, cache=cache)
    else:
        req=request(d,c,rid,registry, cache=cache)
        validate_response(d,req,payload, cache=cache)
        pair=c['decisions'].get(rid)
        ds.need(not pair or read(d,c,pair['approvalRef'], cache=cache)['content']['claimRef']!=req['claimRef'],
                'IMPLEMENTATION_ALREADY_APPROVED')
        active_writer(registry,writer,'reviewer');design.reviewer(d,req,writer,registry,payload,False, cache=cache)
        bound=evidence(d,req,payload,writer,False, cache=cache)
        operator_reuse(d,req,payload,cache=cache)
        from .project_cross_installation import bound_assurance
        ref=save(d,c,'evaluation',dict(claimRef=req['claimRef'],requestDigest=req['requestDigest'],response=payload,verificationBinding=bound,priorScope=req['priorTargets'],independenceAssurance=bound_assurance(req,registry,payload,writer)),writer, cache=cache)
    return publish_receipt(d,c,oid,lineage.key(writer),fingerprint,[ref],cancelled, cache=cache)
