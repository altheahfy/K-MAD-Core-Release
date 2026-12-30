"""O7 Project proposals, independent PLAN and private native FIX.

The .kmad pointer publishes all refs, writer attribution and replay results at
once. Immutable evidence uses the existing Project revision store. Callers hold
auth -> session -> document locks. No Governor paths or decision CLI calls.
"""
import copy
from .project_plan_validation import gate, diagnosed, diagnostic_field, problem as project_problem
import hashlib
from pathlib import Path
import uuid
from . import project_plan_delta as delta

from . import draft_store as ds, project_revision as rev, project_decisions as dec
from . import project_lineage as lineage
from .plan_governance import basis_digest, digest
from .project_document import publish, validate_document, holds_lock, safe_path
from .project_participants import Registry, PLAN_WRITES
from . import project_attribution as attr
from .project_plan_read import MCP_READ, page
from .project_plan_validation import require, reference
from . import project_plan_structure as structure
from . import project_verification as verification

WRITES = frozenset().union(*PLAN_WRITES.values())
READS = ('plan_read', 'plan_history', 'plan_resolve', 'plan_review_request')
KINDS = ('proposal', 'observation', 'feedback', 'feedback-response', 'a-check', 'evaluation', 'fix', 'withdrawal')
RULE_DIGEST = '417cad672cc5b133206b98093a1015f97885365661908033c96716bce1811ca0'


def rules():
    value = ds.decode((Path(__file__).parent/'data/standing-core-rule-set.json').read_bytes())
    ds.need(digest(value) == RULE_DIGEST, 'RULE_SET_UNAVAILABLE')
    return dict(value, digest=RULE_DIGEST)


def text(value):
    ds.text(value); ds.need(bool(value.strip()))


def detail(value):
    ds.text(value,1024*1024);ds.need(len(value.encode('utf-8'))<=1024*1024,'SIZE_LIMIT')


def empty():
    return dict(schemaVersion=1, controlRevision=0, headRef=None, withdrawn=[], fixedRef=None,
                records={k: [] for k in KINDS}, lineage=lineage.empty(), operations={}, attributionState=attr.empty())


def validate_ref(ref):
    ds.exact(ref, ('kind', 'id', 'revision', 'digest'))
    ds.need(ref['kind'] in KINDS); ds.uid(ref['id']); ds.integer(ref['revision']); rev.hexhash(ref['digest'])


def validate_state(value):
    ds.exact(value, ('schemaVersion', 'controlRevision', 'headRef', 'withdrawn', 'fixedRef', 'records', 'lineage', 'operations') +
             (('attributionState',) if 'attributionState' in value else ()))
    if 'attributionState' in value:
        attr.validate(value['attributionState'], validate_ref)
    ds.version(value['schemaVersion']); ds.integer(value['controlRevision'], 0); lineage.validate(value['lineage'])
    ds.exact(value['records'], KINDS)
    for kind, refs in value['records'].items():
        ds.need(type(refs) is list)
        for ref in refs: validate_ref(ref); ds.need(ref['kind'] == kind)
    for ref in [value['headRef'], value['fixedRef']]:
        if ref: validate_ref(ref); ds.need(ref in value['records'][ref['kind']])
    ds.need(type(value['withdrawn']) is list and type(value['operations']) is dict)
    for ref in value['withdrawn']: validate_ref(ref); ds.need(ref in value['records']['proposal'])
    for oid, op in value['operations'].items():
        ds.uid(oid); ds.exact(op, ('inputDigest', 'writer', 'resultRef')); rev.hexhash(op['inputDigest'])
        text(op['writer']); validate_ref(op['resultRef'])


def identity(d, *, cache=None):
    return dict(documentId=d.document['documentId'], projectId=d.document['workspace']['selectedProjectId'])


def state(d, *, cache=None):
    return copy.deepcopy(d.document.get('execution', empty()))


@diagnosed('/material/subject','outcome-current','ACTIVE Outcome with current basis','strategy',path_base='request')
def authority(d, *, cache=None):
    v = dec.decision_view(d)['authority']
    ds.need(v['validity'] == 'ACTIVE' and v['basis'] == 'CURRENT', 'OUTCOME_NOT_CURRENT')
    o = dec.decisions(rev.current(d))['currentOutcome']
    return dict(id=o['id'], revision=o['revision'], acceptedBasisDigest=digest(o['acceptedBasis']),
                contentDigest=digest(o))


def load(d, ref, *, cache=None):
    validate_ref(ref); value = rev.load_blob(d, 'evidence', ref['digest'],cache=cache)
    ds.need(value['kind'] == 'plan-'+ref['kind'] and value['id'] == ref['id'] and
            value['revision'] == ref['revision'] and value['identity'] == identity(d, cache=cache), 'PLAN_REFERENCE_MISMATCH')
    return value


def save_blob(d, c, kind, content, writer, subject, previous=None, *, cache=None):
    value = dict(kind='plan-'+kind, id=previous['id'] if previous else str(uuid.uuid4()),
                 revision=previous['revision']+1 if previous else 1, identity=identity(d, cache=cache),
                 subject=subject, content=copy.deepcopy(content), writer=writer, at=rev.now(), previousRef=previous)
    ref = dict(kind=kind, id=value['id'], revision=value['revision'], digest=rev.immutable(d, 'evidence', value))
    c['records'][kind].append(ref)
    return ref


def coverage(payload, records=None):
    value=structure.validate(payload,validate_ref,records);ac,tp,actions=value['coverage']
    result=dict(expectedRuleIds=[r['id'] for r in rules()['rules']],acIds=sorted(ac),tpIds=sorted(tp),
        mechanismIds=sorted(actions),relations=value['relations'])
    result['coverageInputDigest']=digest(result);return result


def expected(d, session, c, context, *, cache=None):
    try:o=authority(d, cache=cache)
    except ds.DraftError:o=None
    return dict(session=session, controlRevision=c['controlRevision'], proposalRef=c['headRef'], outcomeRef=o,
                authorizationRevision=context.authorization_revision if context else None)


@diagnosed('/material/subject','outcome-matching','Plan subject equals the current Outcome','strategy',path_base='request')
def subject_matches(d,p, *, cache=None):
    ds.need(p['subject']==authority(d, cache=cache),'PLAN_BASIS_STALE')


def file_digest(path):
    path=safe_path(path)
    from .project_source_scan import _effect, read_handle
    with (read_handle(path,path.parent) if _effect.get() is not None else path.open('rb')) as stream:
        import os
        before=os.fstat(stream.fileno())
        raw=stream.read(2*1024*1024+1)
        after=os.fstat(stream.fileno())
        ds.need((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
                (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),'EVIDENCE_STALE')
    ds.need(len(raw)<=2*1024*1024,'OBSERVATION_SIZE_LIMIT')
    return rev.sha(raw)


def refresh_evidence(evidence, document=None, *, on_check=None, cache=None):
    for evidence_index,v in enumerate(evidence):
        with diagnostic_field(f'/evidence/{evidence_index}', 'current-evidence', 'available evidence with current file and scan identity', 'author', path_base='request'):
            observation=v['content']['content']
            ds.need(observation['availability']=='available','EVIDENCE_UNAVAILABLE')
            if observation['provenance']=='host' and 'scan' in observation:
                from .project_source_scan import refresh
                if on_check:
                    on_check("scan-refresh")
                refresh(observation, document=document,cache=cache)
            if observation['provenance']=='host' and 'scan' not in observation:
                for item in observation['files']:
                    if on_check:
                        on_check('file-refresh')
                    try:
                        path=Path(item['path'])
                        if document is not None and observation.get('method')=='bounded-file-hash/no-process':
                            old=Path(observation['scope']);origin=Path(observation['source'])
                            ds.need(origin.parent==old and (origin==document.path or str(origin)==document.document.get('adoptionRef',{}).get('documentPath')),'EVIDENCE_CONTENT_UNVERIFIED')
                            from .project_source_scan import relative
                            try:name=Path(item['path']).relative_to(old)
                            except ValueError:raise ds.DraftError('EVIDENCE_CONTENT_UNVERIFIED') from None
                            path=safe_path(document.root/relative(name.as_posix()))
                        path=safe_path(path);st=path.stat()
                        parents=tuple((str(p),p.stat().st_dev,p.stat().st_ino) for p in path.parents)
                        key=('current-file',str(path),document.document['documentRevision'] if document else None,
                             st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,parents)
                        actual=cache.get(key) if cache is not None else None
                        if actual is None:
                            actual=file_digest(path)
                            if cache is not None and len(cache)<4096:cache[key]=actual
                    except OSError: raise ds.DraftError('EVIDENCE_UNAVAILABLE') from None
                    ds.need(actual==item['digest'],'EVIDENCE_STALE')



def refresh_upstream(d,record):
    from .project_source_scan import Scope,relative,checked,read_handle
    from .project_target_binding import resolve
    context=record.get('upstreamContext');ds.need(context,'DESIGN_UPSTREAM_UNVERIFIED')
    root,token,metadata=resolve(d)
    from .project_content_identity import current_scope
    scope=current_scope(d,root)
    if metadata:scope.paths.extend(Path(metadata[k]) for k in ('gitDir','commonDir'))
    upstream=record['content']['upstream'];path=checked(root/relative(upstream['source']),root)
    ds.need(not scope.excluded(path),'SCAN_SCOPE_DENIED')
    with read_handle(path,root) as stream:
        raw=stream.read(4*1024*1024+1);ds.need(len(raw)<=4*1024*1024,'SIZE_LIMIT')
        ds.need(rev.sha(raw)==upstream['sha256'],'DESIGN_UPSTREAM_STALE')
        ds.need(resolve(d)[1]==token,'TARGET_ROOT_STALE')
        return dict(source=upstream['source'],sha256=upstream['sha256'])

def resolve_verification_facts(d, observations, *, required_refs=(), cache=None):
    """Read current facts without blocking a truthful negative evaluation."""
    required={digest(r) for r in required_refs}
    result=[]
    for ref,record in observations:
        content=record['content']; problem=None
        # Content is rechecked through the current route on every operation.
        # Per-file caches below are keyed by the current handle/stat, never an old path.
        stamp=None
        key=('verification-fact',d.document['documentRevision'],digest(ref),digest(record))
        try:
            refresh_evidence([dict(content=record)],d,cache=cache)
            if 'upstream' in content:stamp=refresh_upstream(d,record)
        except (ds.DraftError,OSError) as error:
            problem=getattr(error,'code','EVIDENCE_UNAVAILABLE')
        result.append(dict(ref=ref,writer=record.get('writer'),identity=record.get('identity'),
            provenance=content.get('provenance'),scope=content.get('scope'),
            observedAt=content.get('observedAt'),publicationVintage=content.get('publicationVintage'),
            method=content.get('method'),claim=content.get('claim'),source=content.get('source'),
            limitations=content.get('limitations'),acIds=content.get('acIds',[]),
            files=content.get('files',[]),scan=content.get('scan'),
            available=problem is None,problem=problem,required=digest(ref) in required))
        from .project_content_identity import evidence_identity
        result[-1]['identityVersion']=1
        result[-1]['sourceIdentity']=evidence_identity(content)
        if cache is not None and len(cache)<4096 and stamp is not None and problem is None:
            cache[key]=copy.deepcopy(result[-1])
    return sorted(result,key=lambda item:digest(item['ref']))


def latest_check(d,c,base, *, cache=None):
    return next(((r,v) for r in reversed(c['records']['a-check']) for v in [load(d,r, cache=cache)]
                if v['subject']==c['headRef'] and v['content']['basisDigest']==base),None)


def structure_view(d,payload,ref=None,*,cache=None):
    if payload['structure'].get('contractVersion')!=5:return structure.legacy_view(payload,ref)
    value=structure.validate(payload,validate_ref,state(d,cache=cache)['records']);value.pop('coverage')
    value['comparisonReadiness']='ready' if value['structuralReady'] else 'unknown'
    return value


def request(d,c,*,cache=None):
    gate(c['headRef'] and c['headRef'] not in c['withdrawn'],'/headRef','current-plan','current non-withdrawn Plan','NO_CURRENT_PLAN','author',path_base='state')
    p=load(d,c['headRef'],cache=cache);subject_matches(d,p,cache=cache);payload=p['content']['payload']
    gate(payload['structure'].get('contractVersion')==5,'/material/content/structure/contractVersion','version','5','PLAN_STRUCTURE_UPGRADE_REQUIRED','author',path_base='request')
    structured=structure_view(d,payload,c['headRef'],cache=cache);cov=coverage(payload)
    cov['proposalRef']=c['headRef'];cov.pop('coverageInputDigest');cov['coverageInputDigest']=digest(cov)
    gate('attributionState' in c,'/lineage','attribution-required','current contribution attribution','ATTRIBUTION_MIGRATION_REQUIRED','author',path_base='request')
    base=basis_digest(p['subject'],payload['plan'],payload['acceptanceCriteria'],payload['testPlan'])
    check=latest_check(d,c,base,cache=cache);feedback=[];prior=[];prerequisites=[]
    if check is None or check[1]['content']['verdict']!='PASS':prerequisites.append(dict(condition='current-a-check',path='/aCheck',status='missing-or-nonpass',nextActor='author'))
    for ref in c['records']['feedback']:
        f=load(d,ref,cache=cache)
        if f['subject']==p['subject'] and f['content']['impact'] in ('major','unknown'):
            responses=[dict(ref=r,content=v) for r in c['records']['feedback-response'] for v in [load(d,r,cache=cache)] if v['content']['feedbackRef']==ref and v['subject']==c['headRef']]
            feedback.append(dict(ref=ref,content=f,response=responses[-1] if responses else None))
            prior.append(dict(target=dict(kind='feedback',recordRef=ref),blocking=True))
            if not responses:prerequisites.append(dict(condition='feedback-response',path=f'/reviewScope/{len(feedback)-1}/response',status='missing',nextActor='author'))
    latest=c['records']['evaluation'][-1] if c['records']['evaluation'] else None
    for ref in c['records']['evaluation']:
        e=load(d,ref,cache=cache);proposal=load(d,e['subject'],cache=cache)
        if proposal['subject']!=p['subject']:continue
        if ref==latest and e['subject']==c['headRef'] and e['content'].get('verificationVersion')==2 and not verification.review_issues(e['content'],'plan-review'):continue
        old=proposal['content']['payload']['structure']
        conditions=e['content'].get('verificationConditions',[])
        if old.get('contractVersion')==5:conditions=verification.normalize_conditions(old)
        oldfixed=next((f for f in c['records']['fix'] if load(d,f,cache=cache)['content']['request']['proposalRef']==e['subject']),None)
        if not conditions and oldfixed:conditions=load(d,oldfixed,cache=cache)['content']['request'].get('verificationConditions',[])
        prior.extend(verification.prior_targets(ref,e['content'],'plan-review',conditions=conditions))
    uses=verification.collect_refs(payload,'plan-review');obs={digest(u['ref']):u['ref'] for u in uses if u['ref']['kind']=='observation'}
    if check:
        for row in check[1]['content'].get('verificationResults',[]):
            for r in row.get('evidenceRefs',[])+row.get('applicabilityDecision',{}).get('evidenceRefs',[]):obs[digest(r)]=r
    evidence=[]
    for ref in obs.values():
        record=load(d,ref,cache=cache);require(record['subject']==p['subject'],'/sourceRefs','subject','same Outcome observation')
        evidence.append(dict(ref=ref,content=record))
    body=dict(kind='kmad-project-plan-review-request',version=7,verificationVersion=2,stage='PLAN',identity=identity(d,cache=cache),
        proposalRef=c['headRef'],material=p,coverage=cov,ruleSet=rules(),basisDigest=base,
        aCheck=dict(ref=check[0],content=check[1]) if check else None,evidence=evidence,
        outcomeMaterial=dec.decisions(rev.current(d))['currentOutcome'],lineage=lineage.merge(c['lineage'],lineage.current(d)),
        attributionState=copy.deepcopy(c['attributionState']),legacyAttribution=payload.get('legacyAttribution'),reviewScope=feedback,
        prerequisites=prerequisites,priorTargets=prior,**{k:structured[k] for k in ('structureContractVersion','structureDigest','ruleViews','relations','unresolved','verificationConditions')})
    body['canonicalRefs']=[c['headRef']]+([check[0]] if check else [])+[r['target']['recordRef'] for r in prior]
    body['verificationState']=dict(stage='plan-review')
    body['evidenceFacts']=resolve_verification_facts(d,[(e['ref'],e['content']) for e in evidence],cache=cache)
    from .project_cross_installation import instruction,prior_issues
    body['priorTargets']+=prior_issues(d,cache=cache)
    body['canonicalRefs']+= [x['target']['recordRef'] for x in body['priorTargets'] if x['target']['kind']=='attribution']
    body['requestDigest']=digest({k:v for k,v in body.items() if k!='evidenceFacts'})
    participant=getattr(d,'participant',None)
    body['crossInstallationGuidance']=instruction(body,participant.installation if participant else p['writer']['installationId'])
    return body


def review_observations(d,req,response,stage,*,cache=None):
    observations={digest(e['ref']):(e['ref'],e['content']) for e in req.get('evidence',[])}
    canonical={digest(r) for r in req.get('canonicalRefs',[])}
    subject=req['material']['subject'] if stage=='plan-review' else req['outcome']
    for use in verification.collect_refs(response,stage,review=True):
        ref=use['ref'];reference(ref,use['paths'][0],validate_ref)
        if ref['kind']=='observation':
            require(ref in state(d,cache=cache)['records']['observation'],use['paths'][0],'membership','Project observation')
            record=load(d,ref,cache=cache);require(record['subject']==subject,use['paths'][0],'subject','same Outcome observation')
            observations[digest(ref)]=(ref,record)
        else:require(digest(ref) in canonical,use['paths'][0],'membership','canonical reference bound to this request')
    return resolve_verification_facts(d,list(observations.values()),cache=cache)


def verification_binding(d,req,response,writer,*,cache=None):
    facts=review_observations(d,req,response,'plan-review',cache=cache)
    check=req['aCheck'];actuals=check['content']['content'].get('verificationResults',[]) if check else []
    bound=verification.check_results(req['verificationConditions'],response.get('verificationResults',[]),'plan-review',
        actuals=actuals,actual_ref=check['ref'] if check else None,validate_ref=validate_ref,
        allowed_refs=[f['ref'] for f in facts],evidence_facts=facts,reviewer=writer,author=check['content']['writer'] if check else None)
    checked=verification.check_evidence(response.get('evidenceChecks',[]),facts,results=bound['results'],reviewer=writer)
    return dict(bound,identityVersion=1,issues=bound['issues']+checked['issues'],ready=bound['ready'] and checked['ready'],facts=facts,
        fingerprint=digest(dict(conditions=req['verificationConditions'],results=bound['results'],facts=facts)))


def latest_evaluation(d,c,req, *, cache=None):
    return next(((r,v) for r in reversed(c['records']['evaluation']) for v in [load(d,r, cache=cache)]
                 if v['content']['requestDigest']==req['requestDigest']),None)


def reviewed_scope(req,response):
    if not response or response.get('requestDigest')!=req.get('requestDigest'):return None
    actual={r['ruleId']:r for r in response.get('ruleResults',[])}
    derived=[dict(actual[r],derived=False) if r in actual else dict(ruleId=r,verdict='REVIEW_REQUIRED',reason='未評価',derived=True) for r in structure.RULES]
    technical=response.get('technical')
    return dict(requestDigest=req['requestDigest'],reviewedScope=response.get('review',{}).get('report'),review=response.get('review'),
        ruleResults=derived,passed=all(r['verdict']=='PASS' and r['reason'].strip() for r in derived) and
        (technical is None or technical['verdict']=='PASS' and bool(technical['reason'].strip())))


def clearance(d,c,registry,*,cache=None):
    req=request(d,c,cache=cache)
    gate(not req['unresolved'],'/unresolved','resolved-structure','AC/work/test coverage','PLAN_STRUCTURE_UNKNOWN','author',path_base='request')
    gate(not req['prerequisites'],'/prerequisites','stage-prerequisites','current PASS A-check and feedback responses','A_CHECK_REQUIRED','author',path_base='request')
    result=latest_evaluation(d,c,req,cache=cache)
    gate(result is not None,'/evaluationRef','evaluation-required','current independent review','INDEPENDENT_PLAN_REQUIRED','reviewer',path_base='state')
    ref,v=result;response=v['content'];issues=verification.review_issues(response,'plan-review')
    gate(not issues,issues[0]['path'] if issues else '/review','independent-review','all Rules and meaning sufficient','PLAN_REVIEW_REQUIRED','reviewer')
    verified=verification_binding(d,req,response,v['writer'],cache=cache)
    gate(verified['ready'],verified['issues'][0]['path'] if verified['issues'] else '/verificationResults','due-verification','due conditions fulfilled','VERIFICATION_INCOMPLETE','reviewer')
    prior=verification.prior_issues(req['priorTargets'],response,req['verificationConditions'],verified,evidence_facts=verified['facts'])
    gate(prior['ready'],'/priorDispositions','prior-findings','previous negatives explicitly resolved','PLAN_REVIEW_REQUIRED','reviewer')
    gate(response.get('verificationBinding',{}).get('fingerprint')==verified['fingerprint'],'/verificationBinding','current-source-identity','unchanged evaluated source identity','REVIEW_STALE','reviewer')
    writer=v['writer'];auth,_=registry.load();participant=auth['participants'].get(writer['participantId']) if auth else None
    gate(auth and auth['installationId']==writer['installationId'] and participant and participant['status']=='active' and participant['role']=='reviewer' and participant['authorizationRevision']==writer['authorizationRevision'],
        '/reviewer','qualification-current','active matching reviewer','REVIEWER_AUTH_STALE','operator',path_base='state')
    check_independence(d,req,writer,registry,response,cache=cache);return req,ref


@diagnosed('/lineage','independent-lineage','qualified noncontributor with current attribution and independently assessed resolutions','reviewer',path_base='request')
def check_independence(d,req,writer,registry,response=None, *, cache=None):
    """Legacy history stays unknown; native mapping plus independent assessment is append-only."""
    require(req.get('version')==7,'/version','version','7','VERIFICATION_CONTRACT_UPGRADE_REQUIRED')
    auth,_=registry.load();contributors=set(req['lineage']['contributors'])
    identities=attr.chain(auth,writer,contributors)
    if response is not None:attr.assess_independence(req,identities,auth,response,clearing=True)
    return identities


def fixed_status(d,c,fixed,registry,diagnostics=None, *, cache=None):
    fixed_current=False
    fixed_problem=None
    fixed_concerns=set()
    if fixed:
        try:
            ds.need(fixed['subject']==authority(d, cache=cache),'PLAN_BASIS_STALE')
            bound=fixed['content']['request'];require(bound.get('version')==7,'/fixed/request/version','migration','new Plan v5 FIX required; historical FIX retained','VERIFICATION_CONTRACT_UPGRADE_REQUIRED')
            ds.need(bound['ruleSet']==rules(),'RULE_SET_STALE')
            from .project_saved_decision import plan as saved_plan
            saved_plan(d,c,fixed,cache=cache)
            fixed_current=True
        except (ds.DraftError,OSError) as exc:
            fixed_problem=getattr(exc,'code','EVIDENCE_UNAVAILABLE')
            if diagnostics is not None:project_problem(diagnostics,exc,'plan',prefix='fixedIssue')
    return fixed_current,fixed_problem,fixed_concerns


def prevent_repeat_fix(d,c,registry, *, cache=None):
    if c['fixedRef']:
        fixed=load(d,c['fixedRef'], cache=cache)
        if fixed['content']['request']['proposalRef']==c['headRef']:
            ds.need(not fixed_status(d,c,fixed,registry, cache=cache)[0],'PLAN_ALREADY_FIXED')


def view(d,session,context=None,registry=None, *, cache=None):
    c=state(d, cache=cache); p=load(d,c['headRef'], cache=cache) if c['headRef'] else None
    current='NO_PLAN';issues=[];req=None;review=None;diagnostics={}
    if p:
        current='WITHDRAWN' if c['headRef'] in c['withdrawn'] else 'PROPOSED'
        try:
            req=request(d,c, cache=cache)
            if registry: _,review=clearance(d,c,registry, cache=cache)
        except ds.DraftError as exc:
            issues.append(exc.payload()['error']['code'])
            project_problem(diagnostics,exc,'plan')
    structural=None
    if p:
        try:structural=structure_view(d,p['content']['payload'],c['headRef'], cache=cache)
        except ds.DraftError as exc:
            structural=dict(structuralReady=False,comparisonReadiness='invalid',diagnostic=exc.payload()['error'])
    fixed=load(d,c['fixedRef'], cache=cache) if c['fixedRef'] else None
    fixed_comparison=('v%d-fixed' % fixed['content']['proposal']['content']['payload']['structure']['contractVersion'] if fixed['content']['proposal']['content']['payload']['structure'].get('contractVersion') == 5 else 'legacy-unassessed') if fixed else None
    fixed_current,fixed_problem,fixed_concerns=fixed_status(d,c,fixed,registry,diagnostics, cache=cache)
    evaluation=latest_evaluation(d,c,req, cache=cache) if req else None
    if fixed:
        from .project_saved_decision import dependencies
        diagnostics['currentDependencyState']=dependencies(resolve_verification_facts(d,[(e['ref'],e['content']) for e in fixed['content']['request']['evidence']],cache=cache))
    if MCP_READ.get():
        return dict(**(dict(reviewedEvaluation=reviewed_scope(req,evaluation[1]['content']) if evaluation else None) if req and req.get('version')==7 else {}), version=2, planExpected=expected(d,session,c,context, cache=cache), proposalRef=c['headRef'],
                    status=current, fixedRef=c['fixedRef'], fixedCurrent=fixed_current,
                    structureSummary={k:structural.get(k) for k in ('structureContractVersion','structuralReady','comparisonReadiness')} if structural else None, fixedComparisonReadiness=fixed_comparison,
                    **diagnostics, clearance=bool(review), evaluationRef=review, issues=issues, ruleSet=rules(),
                    feedbackCount=len(c['records']['feedback']), evaluationCount=len(c['records']['evaluation']),
                    readWith='plan_history/plan_resolve; plan_review_request for the full evaluation packet')
    current_issues=c.get('attributionState',{}).get('issues',{})
    auth=registry.load()[0] if registry and current_issues else None
    concerns=[]
    for key,issue in current_issues.items():
        target=issue['target']
        participant=None
        if target and auth:
            installation,pid=target.split(':')
            if installation==auth['installationId']:
                participant=auth['participants'].get(pid)
        concerns.append(dict(issueRef=key,origin=issue['origin'],target=target,
                             name=participant['name'] if participant else None,reason=issue['reason'],
                             candidate=bool(issue['candidate']),affectsFixed=key in fixed_concerns))
    check=None
    if p:
        payload=p['content']['payload']
        check=latest_check(d,c,basis_digest(p['subject'],payload['plan'],payload['acceptanceCriteria'],payload['testPlan']), cache=cache)
    evaluation=latest_evaluation(d,c,req, cache=cache) if req else None
    return dict(observationCount=len(c['records']['observation']),
                planExpected=expected(d,session,c,context, cache=cache),proposalRef=c['headRef'],proposal=p,status=current,
                attributionIssues=concerns,fixedIssue=fixed_problem,structureView=structural,fixedComparisonReadiness=fixed_comparison,
                headCheck=dict(ref=check[0],record=check[1]) if check else None,
                headEvaluation=dict(ref=evaluation[0],record=evaluation[1]) if evaluation else None,
                **(dict(reviewedEvaluation=reviewed_scope(req,evaluation[1]['content']) if evaluation else None) if req and req.get('version')==7 else {}),
                fixedRef=c['fixedRef'],fixed=fixed,fixedCurrent=fixed_current,request=req,
                **diagnostics,clearance=bool(review),evaluationRef=review,issues=issues,ruleSet=rules(),
                feedback=[dict(ref=r,record=load(d,r, cache=cache)) for r in c['records']['feedback']],
                evaluations=[dict(ref=r,record=load(d,r, cache=cache)) for r in c['records']['evaluation'][-20:]])


def publish_state(d,c,cancelled=None, recheck=None, *, cache=None):
    ds.need(holds_lock(d.lockpath),'LOCK_REQUIRED')
    raw=d.path.read_bytes();value=copy.deepcopy(d.document);c['controlRevision']+=1
    value['execution']=c;value['documentRevision']+=1
    def before_publish():
        if recheck is not None:
            recheck()
        ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
    publish(d.path,value,raw,validate_document,before_publish)
    d.document=value
    ds.effect_committed()


def observation(payload, provenance='agent'):
    from .validation import is_utc_timestamp
    fields=('method','scope','source','publicationVintage','observedAt','availability','claim','limitations','acIds','classification')
    ds.exact(payload, fields)
    for k in fields:
        if k not in ('acIds',):(detail if k in ('claim','limitations','scope') else text)(payload[k])
    ds.need(payload['availability'] in ('available','unavailable','unknown'))
    ds.need(payload['classification'] in ('observation','substantive-contribution'))
    ds.need(is_utc_timestamp(payload['observedAt']),'INVALID_OBSERVATION_TIME')
    ds.need(type(payload['acIds']) is list and all(type(x) is str for x in payload['acIds']))
    return dict(payload,provenance=provenance,contentDigest=digest(payload))


def apply_delta(d,c,packet,save, *, cache=None):
    ds.need(isinstance(packet,dict) and c['headRef'] and packet.get('baseRef')==c['headRef']
            and c['headRef'] not in c['withdrawn'],'STALE')
    validate_ref(packet['baseRef'])
    base=load(d,c['headRef'], cache=cache)['content']['payload']
    return delta.reconstruct(base,packet,save,validate_ref)


def operate(d,session,op,args,context,registry,cancelled=None, *, cache=None):
    ds.need(holds_lock(d.lockpath),'LOCK_REQUIRED');c=state(d, cache=cache)
    if op=='plan_read':
        result=view(d,session,context,registry, cache=cache)
        result['headPayloadDigest']=digest(load(d,c['headRef'], cache=cache)['content']['payload']) if c['headRef'] else None
        if 'operationId' in args:
            ds.uid(args['operationId'])
            result['receipt'] = copy.deepcopy(c['operations'].get(args['operationId']))
        if 'readView' in args:
            from .project_completion_read import project
            return project(result,args['readView'],args.get('readPage'))
        return result
    if op=='plan_review_request':
        value=request(d,c, cache=cache)
        if 'readView' in args:
            from .project_completion_read import project
            return project(value,args['readView'],args.get('readPage'))
        return page(value,args.get('readPage'),request=True) if MCP_READ.get() or 'readPage' in args else dict(request=value)
    if op=='plan_history':
        from .project_completion_read import history as history_page
        refs=[r for k in KINDS for r in c['records'][k]]
        result=history_page(refs,args,'plan')
        if not MCP_READ.get():
            from .project_scan_view import history
            result['observations']=history(d,result['refs'])
        return result
    if op=='plan_resolve':
        ref=args['reference'];validate_ref(ref);ds.need(ref in c['records'][ref['kind']],'UNKNOWN_REFERENCE')
        record=load(d,ref, cache=cache)
        if 'readView' in args:
            from .project_completion_read import project
            return project(record,args['readView'],args.get('readPage'))
        if 'node' in args:
            ds.need(ref == c['headRef'] and ref['kind']=='proposal','STALE')
            node=delta.selected(record['content']['payload'],args['node'])
            return dict(nodeDigest=digest(node), **page(node,args.get('readPage')))
        result=page(record,args.get('readPage')) if MCP_READ.get() or 'readPage' in args else dict(record=record)
        if record.get('kind')=='plan-observation':
            from .project_scan_view import binding_status
            result['targetBinding']=binding_status(d,record)
        return result
    if op == delta.PREVIEW:
        ds.need(context is not None,'UNAUTHENTICATED')
        registry.verify(context,op)
        ds.need(args['expected']==expected(d,session,c,context, cache=cache),'STALE')
        payload, summary = apply_delta(d,c,args['payload'],False, cache=cache)
        coverage(payload,c['records'])
        structure_view(d,payload, cache=cache)
        return summary
    ds.need(op in WRITES and context is not None,'UNAUTHENTICATED');writer=registry.verify(context,op)
    from .project_file_input import fingerprint_body, materialize
    ds.uid(args['operationId']);wanted=args['expected'];input_digest=digest(dict(operation=op,**fingerprint_body(args),writer=writer))
    prior=c['operations'].get(args['operationId'])
    if prior:
        ds.need(prior['inputDigest']==input_digest and prior['writer']==lineage.key(writer),'OPERATION_CONFLICT')
        ds.effect_committed()
        return dict(replayed=True,resultRef=prior['resultRef'],
                    **({'resultPayloadDigest':digest(load(d,prior['resultRef'], cache=cache)['content']['payload'])} if op==delta.SAVE else {}),**view(d,session,context,registry, cache=cache))
    ds.need(wanted==expected(d,session,c,context, cache=cache),'STALE');outcome=authority(d, cache=cache)
    args=materialize(op,args);payload=copy.deepcopy(args['payload'])
    c['lineage']=lineage.merge(c['lineage'],lineage.current(d))
    if op==delta.SAVE:
        payload, summary = apply_delta(d,c,payload,True, cache=cache)
    contribution=op in (delta.SAVE,'plan_save','plan_import','plan_strategy_feedback_write')
    if op in (delta.SAVE,'plan_save','plan_import'):
        require(type(payload) is dict and type(payload.get('structure')) is dict and type(payload['structure'].get('contractVersion')) is int and payload['structure']['contractVersion'] == 5, '/payload/structure/contractVersion','newWriteVersion','5','PLAN_STRUCTURE_UPGRADE_REQUIRED')
        coverage(payload, c['records'])
        structure_view(d,payload, cache=cache)
        auth,_=registry.load()
        if 'attributionState' not in c:
            attr.migrate(c,lambda r:load(d,r, cache=cache),auth)
        for ref in payload.get('sourceRefs',[]):
            source=load(d,ref,cache=cache)
            if ref['kind']=='proposal':c['lineage']=lineage.merge(c['lineage'],source['content']['lineage'])
            elif source['content'].get('classification')=='substantive-contribution':c['lineage']=lineage.merge(c['lineage'],dict(contributors=[lineage.key(source['writer'])],unknown=False))
        c['lineage']=lineage.merge(c['lineage'],dict(contributors=[lineage.key(writer)],unknown=False))
        ref=save_blob(d,c,'proposal',dict(payload=payload,lineage=c['lineage']),writer,outcome,c['headRef'], cache=cache)
        attr.apply_proposal(c,ref,load(d,ref, cache=cache),auth)
        c['headRef']=ref
    elif op=='plan_withdraw':
        ds.exact(payload,('reason',));detail(payload['reason']);ds.need(c['headRef'] is not None,'NO_CURRENT_PLAN')
        subject=c['headRef'];ds.need(subject not in c['withdrawn'],'ALREADY_WITHDRAWN');c['withdrawn'].append(subject)
        ref=save_blob(d,c,'withdrawal',payload,writer,subject, cache=cache)
    elif op in ('plan_observation_write','plan_context_capture'):
        if op=='plan_context_capture':
            ds.exact(payload,('paths','acIds'));ds.need(type(payload['paths']) is list and 0<len(payload['paths'])<=30)
            ds.need(type(payload['acIds']) is list and all(type(x) is str and bool(x) for x in payload['acIds']))
            files=[]
            for name in payload['paths']:
                text(name);p=Path(name)
                ds.need(not p.is_absolute() and '..' not in p.parts,'OBSERVATION_SCOPE_DENIED')
                path=safe_path(d.root/p);resolved=path.resolve()
                ds.need(resolved.is_relative_to(d.root.resolve()) and not resolved.is_relative_to(registry.root.resolve()),'OBSERVATION_SCOPE_DENIED')
                ds.need(path.is_file() and path.stat().st_size<=2*1024*1024,'OBSERVATION_UNAVAILABLE')
                files.append(dict(path=str(resolved),digest=file_digest(path)))
            obs=dict(provenance='host',method='bounded-file-hash/no-process',scope=str(d.root),source=str(d.path),
                     publicationVintage='not-observed',observedAt=rev.now(),availability='available',claim='File bytes observed; execution/permissions/semantic freshness not proved',
                     limitations='No repository hooks or processes executed',acIds=payload['acIds'],classification='observation',files=files)
        else:obs=observation(payload)
        ref=save_blob(d,c,'observation',obs,writer,outcome, cache=cache)
        contribution=obs['classification']=='substantive-contribution'
    elif op=='plan_strategy_feedback_write':
        ds.exact(payload,('proposalRef','text','sourceRefs','impact'));detail(payload['text'])
        ds.need(payload['proposalRef']==c['headRef'],'PLAN_REFERENCE_MISMATCH')
        ds.need(payload['impact'] in ('minor','major','unknown'))
        ds.need(type(payload['sourceRefs']) is list)
        for i, r in enumerate(payload['sourceRefs']):
            reference(r,f'/payload/sourceRefs/{i}',validate_ref)
            require(r in c['records'][r['kind']],f'/payload/sourceRefs/{i}','membership','reference in current Project','UNKNOWN_REFERENCE')
            load(d,r, cache=cache)
        ref=save_blob(d,c,'feedback',payload,writer,outcome, cache=cache)
    elif op=='plan_feedback_response':
        ds.exact(payload,('feedbackRef','reason','evidenceRefs'));detail(payload['reason'])
        ds.need(payload['feedbackRef'] in c['records']['feedback'],'UNKNOWN_FEEDBACK')
        ds.need(c['headRef'] is not None,'NO_CURRENT_PLAN')
        for r in payload['evidenceRefs']:load(d,r, cache=cache)
        ref=save_blob(d,c,'feedback-response',payload,writer,c['headRef'], cache=cache)
    elif op=='plan_a_check':
        from .project_plan_validation import exact
        exact(payload,('verificationVersion','verdict','reason'),'/payload',('limitations','verificationResults'))
        require(payload['verificationVersion']==2,'/payload/verificationVersion','version','2')
        structure.prose(payload['reason'],'/payload/reason')
        if 'limitations' in payload:structure.prose(payload['limitations'],'/payload/limitations')
        ds.need(payload['verdict'] in ('PASS','FAIL','REVIEW_REQUIRED'))
        ds.need(c['headRef'] is not None and c['headRef'] not in c['withdrawn'],'NO_CURRENT_PLAN')
        p=load(d,c['headRef'], cache=cache);subject_matches(d,p, cache=cache);material=p['content']['payload']
        for row in payload.get('verificationResults',[]):
            for evidence in row.get('evidenceRefs',[]):
                reference(evidence,'/payload/verificationResults/evidenceRefs',validate_ref,'observation')
                observed=load(d,evidence,cache=cache)
                require(observed['subject']==outcome,'/payload/verificationResults/evidenceRefs','subject','same Outcome observation')
        verification.check_results(verification.normalize_conditions(material['structure']),payload.get('verificationResults',[]),'plan-review',validate_ref=validate_ref,allowed_refs=[r for row in payload.get('verificationResults',[]) for r in row.get('evidenceRefs',[])])
        ref=save_blob(d,c,'a-check',dict(payload,basisDigest=basis_digest(outcome,material['plan'],material['acceptanceCriteria'],material['testPlan'])),writer,c['headRef'], cache=cache)
    elif op=='plan_review_submit':
        req=request(d,c, cache=cache)
        identities=check_independence(d,req,writer,registry, cache=cache)
        verification.validate_review(payload,'plan-review',validate_ref)
        require(payload['requestDigest']==req['requestDigest'],'/payload/requestDigest','request-current','current request','REVIEW_STALE')
        verification.validate_prior_response(payload,req['priorTargets'],validate_ref)
        binding=verification_binding(d,req,payload,writer,cache=cache)
        auth,_=registry.load();attr.assess_independence(req,identities,auth,payload,clearing=False)
        from .project_cross_installation import assess
        assurance=assess(req,registry.load()[0],payload,identities)
        ref=save_blob(d,c,'evaluation',dict(payload,verificationBinding=binding,independenceAssurance=dict(assurance,writer=writer)),writer,c['headRef'], cache=cache)
        if payload['lineageAssessment']['conclusion']=='unknown':
            attr.add_issue(c['attributionState'],ref,'reviewer',0,lineage.key(writer),payload['lineageAssessment']['reason'])
    else:raise ds.DraftError('UNKNOWN_OPERATION')
    if contribution:c['lineage']=lineage.merge(c['lineage'],dict(contributors=[lineage.key(writer)],unknown=False))
    c['operations'][args['operationId']]=dict(inputDigest=input_digest,writer=lineage.key(writer),resultRef=ref)
    def recheck_delta():
        registry.verify(context,op)
        ds.need(wanted == expected(d,session,state(d, cache=cache),context, cache=cache),'STALE')
    publish_state(d,c,cancelled,recheck_delta if op==delta.SAVE else None, cache=cache)
    session=dict(session,documentRevision=d.document['documentRevision'])
    return dict(replayed=False,resultRef=ref,**({'resultPayloadDigest':summary['resultPayloadDigest']} if op==delta.SAVE else {}),**view(d,session,context,registry, cache=cache))


def preview(d,session,registry, *, cache=None):
    c=state(d, cache=cache);req,review=clearance(d,c,registry, cache=cache);auth,_=registry.load()
    prevent_repeat_fix(d,c,registry, cache=cache)
    value=dict(identity=identity(d, cache=cache),expected=expected(d,session,c,None, cache=cache),proposalRef=c['headRef'],
               requestDigest=req['requestDigest'],evaluationRef=review,ruleSet=rules(),authRevision=auth['revision'],
               outcomeRef=authority(d, cache=cache),operationId=str(uuid.uuid4()))
    if req['version'] in (7,):
        evaluation=load(d,review, cache=cache)
        writer=evaluation['writer']
        identities=attr.chain(auth,writer,req['lineage']['contributors'])
        related=attr.applicable(req['attributionState'],identities)
        issues=req['attributionState']['issues']
        def summaries(keys):
            return [dict(issueRef=k,target=issues[k]['target'],reason=issues[k]['reason']) for k in sorted(keys)]
        value['independence']=dict(oldUnknown=req['lineage']['unknown'],assessment=evaluation['content']['lineageAssessment'],
                                   related=summaries(related),other=summaries(set(issues)-related))
    value['structureSummary']=dict(contractVersion=5,structureDigest=req['structureDigest'],
        actionCount=len(req['material']['content']['payload']['structure']['actions']),unresolved=req['unresolved'],
        fidelity=load(d,review,cache=cache)['content']['review']['fidelity'])
    value['reviewedEvaluation']=reviewed_scope(req,load(d,review,cache=cache)['content'])
    value['verificationConditions']=req['verificationConditions']
    value['evidenceFingerprint']=digest(req['evidenceFacts'])
    value['previewDigest']=digest(value)
    return value


from .project_source_scan import effect_guard


@effect_guard
@diagnosed('/previewDigest','exact-preview','current exact FIX preview and native confirmation','operator',path_base='arguments')
def confirm(d,session,registry,p, *, cache=None):
    c=state(d, cache=cache);prior=c['operations'].get(p['operationId'])
    if prior:
        ds.need(prior['inputDigest']==p['previewDigest'] and prior['writer']=='Operator/native','OPERATION_CONFLICT')
        ds.effect_committed()
        return dict(replayed=True,resultRef=prior['resultRef'])
    req,review=clearance(d,c,registry, cache=cache);auth,_=registry.load()
    ds.need(p['identity']==identity(d, cache=cache) and p['expected']==expected(d,session,c,None, cache=cache) and
            p['requestDigest']==req['requestDigest'] and p['evaluationRef']==review and
            p['evidenceFingerprint']==digest(req['evidenceFacts']) and
            p['authRevision']==auth['revision'] and p['ruleSet']==rules(),'NATIVE_PREVIEW_STALE')
    prevent_repeat_fix(d,c,registry, cache=cache)
    content=dict(proposal=load(d,c['headRef'], cache=cache),request=req,evaluation=load(d,review, cache=cache),previousFixedRef=c['fixedRef'],
                 decision='FIX_AS_IMPLEMENTATION_BASIS',operationId=p['operationId'],limitations='Profile identity is not human authentication; arbitrary same-user code is outside scope')
    ref=save_blob(d,c,'fix',content,'Operator/native',authority(d, cache=cache), cache=cache);c['fixedRef']=ref
    if req['version'] in (7,):
        for key in content['evaluation']['content']['lineageAssessment'].get('acceptedResolutions',[]):
            del c['attributionState']['issues'][key]
    c['operations'][p['operationId']]=dict(inputDigest=p['previewDigest'],writer='Operator/native',resultRef=ref)
    publish_state(d,c, cache=cache)
    return dict(replayed=False,resultRef=ref)
