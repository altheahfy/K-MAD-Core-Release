"""Target Design proposals and private exact approval, under the existing Project locks."""
import copy
from .project_plan_validation import text as diagnostic_text
from .project_plan_validation import gate, require, diagnosed, PlanInputError, problem as project_problem
from pathlib import Path
import uuid

from . import draft_store as ds, project_execution as plan, project_revision as rev
from . import project_lineage as lineage, project_attribution as attribution
from . import project_design_compare as comparison
from . import project_verification as verification
from .project_document import holds_lock, publish, validate_document
from .project_plan_read import page, MCP_READ
from .plan_governance import digest

KINDS = ('proposal', 'evaluation', 'approval', 'binding', 'withdrawal')
identity = plan.identity


def state(d, *, cache=None):
    return copy.deepcopy(d.document.get('design', dict(
        controlRevision=0, headRef=None, approved=None, records={k: [] for k in KINDS},
        withdrawn=[], operations={}, rounds={})))


def validate_state(c):
    ds.exact(c, ('controlRevision', 'headRef', 'approved', 'records', 'withdrawn', 'operations', 'rounds'))
    ds.integer(c['controlRevision'], 0)
    ds.exact(c['records'], KINDS)
    for kind, refs in c['records'].items():
        ds.need(isinstance(refs, list))
        for ref in refs:
            ds.exact(ref, ('kind', 'id', 'revision', 'digest'))
            ds.need(ref['kind'] == kind)
            ds.uid(ref['id'])
            ds.integer(ref['revision'])
            rev.hexhash(ref['digest'])
    for key, kind in [('approved', 'approval'), ('headRef', 'proposal')]:
        ds.need(c[key] is None or c[key] in c['records'][kind])
    ds.need(all(r in c['records']['proposal'] for r in c['withdrawn']))
    for op_id, receipt in c['operations'].items():
        ds.uid(op_id)
        ref = receipt['resultRef']
        ds.need(ref in c['records'][ref['kind']])
    for ref in c['rounds'].values():
        ds.need(ref in c['records']['binding'])


def read(d, c, ref, kind=None, *, cache=None):
    ds.need(isinstance(ref, dict) and ref.get('kind') in KINDS and
            ref in c['records'][ref['kind']] and (kind is None or ref['kind'] == kind),
            'UNKNOWN_DESIGN_REFERENCE')
    blob = rev.load_blob(d, 'evidence', ref['digest'],cache=cache)
    ds.need(blob['identity'] == identity(d) and blob['kind'] == 'design-' + ref['kind']
            and blob['revision'] == ref['revision'] and blob['id'] == ref['id'], 'DESIGN_REFERENCE_MISMATCH')
    return blob


def save(d, c, kind, content, writer, previous=None, *, cache=None):
    rid = previous['id'] if previous else str(uuid.uuid4())
    version = previous['revision'] + 1 if previous else 1
    blob = dict(kind='design-' + kind, id=rid, revision=version, identity=identity(d),
                writer=writer, content=content, previousRef=previous, at=rev.now())
    ref = dict(kind=kind, id=rid, revision=version, digest=rev.immutable(d, 'evidence', blob))
    c['records'][kind].append(ref)
    return ref


def publish_receipt(d, c, operation_id, writer, input_digest, ref, cancelled=None, *, cache=None):
    ds.need(holds_lock(d.lockpath), 'LOCK_REQUIRED')
    c['operations'][operation_id] = dict(writer=writer, inputDigest=input_digest, resultRef=ref)
    c['controlRevision'] += 1
    value = copy.deepcopy(d.document)
    value['design'] = c
    value['documentRevision'] += 1
    publish(d.path, value, d.path.read_bytes(), validate_document,
            lambda: ds.need(cancelled is None or not cancelled.is_set(), 'CANCELLED'))
    d.document = value
    ds.effect_committed()
    return dict(resultRef=ref, replayed=False)


@diagnosed('/fixedPlanRef','fixed-plan-current','current FIX with matching authority, evidence and qualified review','author',path_base='request')
def fixed(d, ref, registry, *, cache=None):
    control = plan.state(d, cache=cache)
    ds.need(ref and ref == control['fixedRef'], 'FIXED_PLAN_REQUIRED')
    record = plan.load(d, ref, cache=cache)
    current, problem, concerns = plan.fixed_status(d, control, record, registry, cache=cache)
    ds.need(current, problem or 'FIXED_PLAN_STALE')
    req = record['content']['request']
    ds.need(req.get('structureContractVersion') == 5, 'LEGACY_PLAN_AMENDMENT_REQUIRED')
    return req


def input_payload(operation):
    from .project_protocol import obj,S,UUID,HASH,RECORD_REF,items,observation_schema
    from .project_plan_structure import action_schema
    prose=dict(type='string',maxLength=1048576)
    if operation=='design_withdraw':return obj(dict(reason=prose))
    if operation=='design_bind_round':return obj(dict(roundId=UUID,approvedRef=RECORD_REF))
    if operation=='design_evaluate':return verification.review_schema('design-review',RECORD_REF)
    effective=obj(dict(sections=dict(type='object',additionalProperties=prose),
        actions=items(action_schema(RECORD_REF,design=True),maxItems=1024),
        verificationDetails=items(obj(dict(testId=S,method=prose,scope=prose,environment=prose,
            applicabilityDecision=verification.decision_schema(RECORD_REF)),['testId','method','scope']),maxItems=1024),
        observations=items(obj(dict(ref=RECORD_REF,observation=observation_schema(),
            upstream=obj(dict(source=S,sha256=HASH))),['ref','observation']),maxItems=1024)),
        ['sections','actions','verificationDetails'])
    return obj(dict(dependencyContractVersion=dict(const=4),fixedPlanRef=RECORD_REF,effective=effective,
        impact=prose,adoptedContributions=items(obj(dict(participant=S,sourceRef=S,section=S)))),
        ['dependencyContractVersion','fixedPlanRef','effective','impact'])


def materialize(d,c,payload,*,cache=None):
    return copy.deepcopy(payload['effective']), (read(d,c,c['headRef'],cache=cache)['content']['contributors'] if c['headRef'] else [])


def build(d,c,payload,writer,registry,*,cache=None):
    from .project_plan_validation import exact
    exact(payload,('dependencyContractVersion','fixedPlanRef','effective','impact'),'/payload',('adoptedContributions',))
    dependency_version(payload);baseline=fixed(d,payload['fixedPlanRef'],registry,cache=cache)
    effective,contributors=materialize(d,c,payload,cache=cache)
    exact(effective,('sections','actions','verificationDetails'),'/payload/effective',('observations',))
    plan.structure.array(effective.get('observations',[]),'/payload/effective/observations')
    observed = {}
    for item in effective.get('observations', []):
        ds.exact(item, ('ref', 'observation', 'upstream') if 'upstream' in item else ('ref', 'observation'))
        ref = item['ref']
        plan.validate_ref(ref)
        ds.need(ref['kind'] == 'observation' and ref['revision'] == 1)
        content = plan.observation(item['observation'])
        if 'upstream' in item:
            upstream = item['upstream']
            ds.exact(upstream, ('source', 'sha256'))
            plan.text(upstream['source'])
            path = Path(upstream['source'])
            ds.need(path.parts and not path.anchor and '..' not in path.parts
                    and path.as_posix() == upstream['source'], 'DESIGN_SOURCE_INVALID')
            rev.hexhash(upstream['sha256'])
            version = 'sha256:' + upstream['sha256']
            ds.need(content['source'] == upstream['source'] and content['publicationVintage'] == version
                    and content['scope'] == 'artifact-bytes:' + upstream['source'] + '@' + version,
                    'DESIGN_UPSTREAM_MISMATCH')
            content = dict(content, upstream=upstream)
        ds.need(ref['digest'] == digest(content) and
                ref['digest'] not in observed, 'DESIGN_REFERENCE_INVALID')
        observed[ref['digest']] = dict(content=content, writer=writer, identity=identity(d))
        if 'upstream' in content:
            from .project_target_binding import resolve
            root,token,_=resolve(d)
            observed[ref['digest']]['upstreamContext']=dict(session=str(registry.session_path),registry=str(registry.root),binding=token)

    sections=effective['sections'];require(type(sections) is dict,'/payload/effective/sections','shape','sections object')
    require(len(sections)<=1024,'/payload/effective/sections','size','at most 1024 sections')
    for key,value in sections.items():
        plan.structure.identifier(key,'/payload/effective/sections');plan.structure.prose(value,'/payload/effective/sections')
    original=baseline['material']['content']['payload']['structure']
    plan.structure.validate_actions(effective['actions'],{a['id'] for a in original['actions']},path='/payload/effective/actions',design=True,validate_ref=plan.validate_ref)
    conditions=verification.design_conditions(baseline['verificationConditions'],effective['verificationDetails'],plan.validate_ref)
    uses=verification.collect_refs(payload,'design-review');members=plan.state(d,cache=cache)['records']['observation']
    local_refs=[i['ref'] for i in effective.get('observations',[])]
    require(all(r not in members for r in local_refs),'/payload/effective/observations','identity','new inline observation','OBSERVATION_CONFLICT')
    observations=[]
    for use in uses:
        ref=use['ref'];plan.validate_ref(ref)
        require(ref['kind']=='observation' and ref in [*members,*local_refs],use['paths'][0],'membership','Project or local observation')
        record=observed.get(ref['digest']) or plan.load(d,ref,cache=cache)
        if ref not in local_refs:require(record['subject']==plan.authority(d,cache=cache),use['paths'][0],'subject','current Outcome observation')
        observations.append((ref,record))
    plan.structure.prose(payload['impact'],'/payload/impact');contributors=set(contributors);contributors.add(lineage.key(writer))
    for ref,record in observations:
        if record['content'].get('classification')=='substantive-contribution':contributors.add(lineage.key(record['writer']))
    for contribution in payload.get('adoptedContributions',[]):
        ds.exact(contribution,('participant','sourceRef','section'))
        ds.need(contribution['section'] in sections and contribution['sourceRef'] in {r['digest'] for r,_ in observations},'DESIGN_SOURCE_INVALID')
        contributors.add(contribution['participant'])
    lineage.validate(dict(contributors=sorted(contributors),unknown=False))
    return dict(payload,effective=effective,contributors=sorted(contributors),diagnostics=comparison.compare(original,effective),
        verificationConditions=conditions,effectiveDigest=digest(effective),outcome=plan.authority(d,cache=cache),localObservations=observed)


def request(d,c,ref,registry,*,cache=None):
    gate(ref and ref not in c['withdrawn'],'/proposalRef','current-design','current non-withdrawn Design','NO_CURRENT_DESIGN','author',path_base='state')
    proposal=read(d,c,ref,'proposal',cache=cache);data=proposal['content'];dependency_version(data)
    fixed_request=fixed(d,data['fixedPlanRef'],registry,cache=cache)
    gate(data['outcome']==plan.authority(d,cache=cache),'/material/content/outcome','basis-current','current Outcome','DESIGN_BASIS_STALE','author',path_base='request')
    prior=[];prior_refs=[];latest=c['records']['evaluation'][-1] if c['records']['evaluation'] else None
    for oldref in c['records']['evaluation']:
        old=read(d,c,oldref,cache=cache)['content'];op=read(d,c,old['proposalRef'],cache=cache)['content']
        if op['outcome']!=data['outcome']:continue
        response=old['response']
        if oldref==latest and old['proposalRef']==ref and response.get('verificationVersion')==2 and not verification.review_issues(response,'design-review'):continue
        prior_refs.append(oldref)
        replaced=op['fixedPlanRef']!=data['fixedPlanRef']
        prior.extend(verification.prior_targets(oldref,dict(response,verificationBinding=old.get('verificationBinding',{})),
            'design-review',conditions=op.get('verificationConditions',[]),superseded=replaced))
    value=dict(proposalRef=ref,material=proposal,fixedPlanRef=data['fixedPlanRef'],fixedRequest=fixed_request,
        priorReviewRefs=prior_refs,priorTargets=prior,canonicalRefs=[ref,data['fixedPlanRef'],*prior_refs],
        ruleSet=plan.rules(),diagnostics=data['diagnostics'],lineage=lineage.merge(lineage.current(d),dict(contributors=data['contributors'],unknown=False)),
        attributionState=plan.state(d,cache=cache).get('attributionState'),structureContractVersion=5,dependencyContractVersion=4,verificationVersion=2,
        verificationConditions=data['verificationConditions'],verificationState=dict(stage='design-review'),
        planVerification=plan.load(d,data['fixedPlanRef'],cache=cache)['content']['evaluation']['content'].get('verificationBinding',{}).get('results',[]))
    value['evidenceUses']=verification.collect_refs(data['payload'] if 'payload' in data else {k:data[k] for k in ('effective','fixedPlanRef','dependencyContractVersion','impact')},'design-review')
    refs=[r for r in evidence_targets(value).values() if r['kind']=='observation']
    value['evidenceFacts']=plan.resolve_verification_facts(d,[(r,evidence_observation(d,value,r,cache=cache)) for r in refs],cache=cache)
    value['evidenceFacts'] += [dict(ref=r,canonical=True,available=True,provenance='canonical',writer='Operator/native',problem=None) for r in value['canonicalRefs']]
    value['changes']=[]
    previous=proposal.get('previousRef')
    if previous:
        before=read(d,c,previous,cache=cache)['content']['effective']
        value['changes']=[k for k in sorted(set(before)|set(data['effective'])) if before.get(k)!=data['effective'].get(k)]
    from .project_cross_installation import instruction,prior_issues
    value['priorTargets']+=prior_issues(d,cache=cache)
    value['canonicalRefs']+= [x['target']['recordRef'] for x in value['priorTargets'] if x['target']['kind']=='attribution']
    value['requestDigest']=digest({k:v for k,v in value.items() if k!='evidenceFacts'})
    value['crossInstallationGuidance']=instruction(value,registry.load()[0]['installationId'])
    return value


def reviewer(d, req, writer, registry, response, clearing, *, cache=None):
    auth, _ = registry.load()
    participant = auth['participants'].get(writer['participantId'])
    gate(participant and participant['status'] == 'active' and participant['role'] == 'reviewer'
            and participant['authorizationRevision'] == writer['authorizationRevision'],
            '/reviewer','qualification-current','active matching reviewer authorization','REVIEWER_AUTH_STALE','operator',path_base='state')
    identities = attribution.chain(auth, writer, req['lineage']['contributors'])
    plan.structure.prose(response['nonContribution'],'/payload/nonContribution')
    adapted = dict(req, material=req['fixedRequest']['material'])
    attribution.assess_independence(adapted, identities, auth, response, clearing=clearing)


def review_evidence(d,req,response,*,cache=None):
    uses=verification.collect_refs(response,'design-review',review=True);known=evidence_targets(req);extra={}
    members=plan.state(d,cache=cache)['records']['observation']
    for use in uses:
        ref=use['ref'];plan.validate_ref(ref)
        if digest(ref) in known:continue
        require(ref['kind']=='observation' and ref in members,use['paths'][0],'membership','current Project observation or request canonical ref')
        extra[digest(ref)]=ref
    value=dict(req,reviewEvidence=[*req.get('reviewEvidence',[]),*extra.values()])
    value['evidenceFacts']=req['evidenceFacts']+plan.resolve_verification_facts(d,[(r,evidence_observation(d,req,r,cache=cache)) for r in extra.values()],cache=cache)
    return value


def result_binding(req,response,writer):
    return verification.check_results(req['verificationConditions'],response.get('verificationResults',[]),'design-review',
        actual_ref=req['proposalRef'],validate_ref=plan.validate_ref,allowed_refs=list(evidence_targets(req).values()),
        evidence_facts=req['evidenceFacts'],reviewer=writer,author=req['material']['writer'],inherited=req.get('planVerification',[]))


def dependency_problems(d, req, response, writer, diagnostics=None, *, cache=None):
    bound=result_binding(req,response,writer)
    checked=verification.check_evidence(response.get('evidenceChecks',[]),req['evidenceFacts'],
        results=bound['results'],reviewer=writer)
    problems=[]
    for issue in [*bound['issues'],*checked['issues']]:
        key=digest(issue)
        problems.append(dict(id=key,code='VERIFICATION_INCOMPLETE',detail=issue['reason'],dependencyRef=key,path=issue.get('path','/evidenceFacts')))
    if diagnostics is not None:
        diagnostics.extend(dict(dependencyRef=digest(f['ref']),targetRef=f['ref'],
            state='verified' if f['available'] else 'unavailable',reason=f.get('problem'),
            method=f.get('method'),nextActor=None if f['available'] else 'author') for f in req['evidenceFacts'])
    return problems


def dependency_version(proposal):
    require(type(proposal.get('dependencyContractVersion')) is int and proposal['dependencyContractVersion']==4,
        '/payload/dependencyContractVersion','version','4','UNSUPPORTED_DEPENDENCY_CONTRACT')
    return 4





def evidence_targets(req):
    original=req['fixedRequest']['material']['content']['payload'];data=req['material']['content']
    refs=[u['ref'] for u in verification.collect_refs(original,'plan-review')]
    refs += [u['ref'] for u in verification.collect_refs(data,'design-review')]
    refs += req.get('canonicalRefs',[req['fixedPlanRef'],req['proposalRef']])+req.get('reviewEvidence',[])
    refs += [r for row in req.get('planVerification',[]) for r in row.get('evidenceRefs',[])]
    return {digest(r):r for r in refs}


def evidence_observation(d, req, ref, *, cache=None):
    plan.validate_ref(ref)
    ds.need(ref['kind']=='observation','DESIGN_EVIDENCE_INVALID')
    local=req['material']['content']['localObservations'].get(ref['digest'])
    if local:
        ds.need(local['identity']==identity(d),'DESIGN_REFERENCE_MISMATCH')
        return local
    result=plan.load(d,ref, cache=cache)
    ds.need(result['subject']==plan.authority(d, cache=cache),'DESIGN_BASIS_STALE')
    return result


def downstream_obligations(d, approval_ref, registry=None, *, cache=None):
    c=state(d, cache=cache);approval=read(d,c,approval_ref,'approval', cache=cache)['content']
    proposal=read(d,c,approval['proposalRef'],'proposal', cache=cache)['content'];dependency_version(proposal)
    evaluation=read(d,c,approval['evaluationRef'],'evaluation', cache=cache)['content']
    ds.need(evaluation['proposalRef']==approval['proposalRef'] and
            evaluation['response']['requestDigest']==approval['requestDigest'],'DESIGN_REVIEW_STALE')
    conditions=proposal['verificationConditions']
    return dict(designApprovalRef=approval_ref,designEvaluationRef=approval['evaluationRef'],
        verificationConditions=conditions,
        implementation=[r for r in conditions if verification.required_for_stage(r,'implementation')],
        completion=[r for r in conditions if verification.required_for_stage(r,'completion')])





def validate_response(req,response):
    verification.validate_review(response,'design-review',plan.validate_ref)
    gate(response['requestDigest']==req['requestDigest'],'/payload/requestDigest','request-current','same current requestDigest','DESIGN_REVIEW_STALE','reviewer',path_base='arguments')
    verification.validate_prior_response(response,req['priorTargets'],plan.validate_ref)


def clearance(d, c, proposal, registry, evaluation_ref=None, diagnostics=None, *, cache=None):
    req = request(d, c, proposal, registry, cache=cache)
    history = [r for r in c['records']['evaluation']
               if read(d, c, r, cache=cache)['content']['proposalRef'] == proposal]
    if evaluation_ref is not None:
        ds.need(evaluation_ref in history, 'DESIGN_REVIEW_STALE')
        original = read(d, c, evaluation_ref, cache=cache)
        for subsequent in history[history.index(evaluation_ref) + 1:]:
            later = read(d, c, subsequent, cache=cache)
            ds.need(later['writer'] == original['writer'] and later['content'] == original['content'],
                    'DESIGN_REVIEW_STALE')
    evaluation_ref = history[-1] if history else None
    gate(evaluation_ref is not None,'/evaluationRef','evaluation-required','independent evaluation of current proposal','UNKNOWN_DESIGN_REFERENCE','reviewer',path_base='state')
    evaluation = read(d, c, evaluation_ref, 'evaluation', cache=cache)
    ds.need(evaluation['content']['proposalRef'] == proposal, 'DESIGN_REVIEW_STALE')
    response = evaluation['content']['response']
    req=review_evidence(d,req,response,cache=cache)
    validate_response(req, response)
    reviewer(d, req, evaluation['writer'], registry, response, True, cache=cache)
    comparison.check_fidelity(req, response['review'])
    problems = dependency_problems(d, req, response, evaluation['writer'], diagnostics, cache=cache)
    if problems:
        gate(False,problems[0]['path'],problems[0]['detail'],'sufficient current verification evidence','VERIFICATION_INCOMPLETE','reviewer',path_base='request')
    saved=evaluation['content'].get('verificationBinding',{})
    old={digest(f['ref']):f for f in saved.get('facts',[])}
    consumed={digest(r) for row in saved.get('results',[]) for r in row.get('evidenceRefs',[])}
    consumed.update(digest(row['targetRef']) for row in response.get('evidenceChecks',[]) if row.get('use','support')=='support')
    gate(all(old.get(digest(f['ref']))==f for f in req['evidenceFacts'] if f.get('required') or digest(f['ref']) in consumed),
        '/verificationBinding','current-source-identity','unchanged evaluated source identity','DESIGN_REVIEW_STALE','reviewer')
    issues=verification.review_issues(response,'design-review',facts=req['evidenceFacts'],writer=evaluation['writer'])
    binding=result_binding(req,response,evaluation['writer'])
    prior=verification.prior_issues(req['priorTargets'],response,req['verificationConditions'],binding,evidence_facts=req['evidenceFacts'])
    gate(not issues and prior['ready'],'/review','review-adequate','all current and prior conditions satisfied','DESIGN_REVIEW_REQUIRED','reviewer')
    return req, evaluation_ref, response


def summary(d,c,req,response,writer,rows=None,*,cache=None):
    req=review_evidence(d,req,response,cache=cache)
    diagnostics=req['diagnostics']+dependency_problems(d,req,response,writer,rows,cache=cache)
    binding=result_binding(req,response,writer)
    prior=verification.prior_issues(req['priorTargets'],response,req['verificationConditions'],binding,evidence_facts=req['evidenceFacts'])
    return dict(diagnostics=diagnostics,counts={code:sum(v['code']==code for v in diagnostics) for code in {v['code'] for v in diagnostics}},
        mapping=response.get('review'),technical=response.get('technical'),rules=response.get('ruleResults',[]),
        currentApproved=c['approved'],priorClosure=prior,reviewedEvaluation=plan.reviewed_scope(req,response))


def view(d, session, context, registry, *, cache=None):
    c = state(d, cache=cache)
    value = dict(designExpected=plan.expected(d, session, c, context, cache=cache), proposalRef=c['headRef'],
                 approvedRef=c['approved'], clearance=False, approvedCurrent=False,
                 nextAction='author: submit design', fixedPlanRef=plan.state(d, cache=cache)['fixedRef'])
    if not MCP_READ.get():
        # Raw saved facts survive request/clearance errors. No extra authority decision.
        facts = dict(withdrawn=c['headRef'] in c['withdrawn'], submission=None,
                     evaluation=None, evaluationCount=0, approval=None, rounds=list(c['rounds'].items()))
        value['progress'] = facts
        facts['roundBindings'] = []
        for rid, binding_ref in c['rounds'].items():
            row=dict(roundId=rid,bindingRef=binding_ref,availability='unavailable')
            try:
                binding=read(d,c,binding_ref,'binding', cache=cache)['content']
                approval=read(d,c,binding['approvedRef'],'approval', cache=cache)['content']
                proposal=read(d,c,approval['proposalRef'],'proposal', cache=cache)['content']
                ds.need(binding['proposalRef']==approval['proposalRef'] and
                        binding['effectiveDigest']==approval['effectiveDigest'],'ROUND_BASIS_CONFLICT')
                row.update(availability='available',fixedPlanRef=proposal['fixedPlanRef'],
                           approvedDesignRef=binding['approvedRef'],designProposalRef=binding['proposalRef'])
            except (ds.DraftError,OSError) as exc:
                row['problem']=getattr(exc,'code','EVIDENCE_UNAVAILABLE')
            facts['roundBindings'].append(row)
        for name, ref in [('submission', c['headRef']), ('approval', c['approved'])]:
            if ref:
                try:
                    blob = read(d, c, ref, cache=cache)
                    facts[name] = dict(ref=ref, at=blob['at'], writer=blob['writer'],
                        **(dict(content=blob['content']) if name == 'approval' else {}))
                    if name=='submission':facts[name]['fixedPlanRef']=blob['content']['fixedPlanRef']
                except (ds.DraftError, OSError) as exc:
                    facts[name + 'Error'] = getattr(exc, 'code', 'EVIDENCE_UNAVAILABLE')
        try:
            for ref in c['records']['evaluation']:
                blob = read(d, c, ref, cache=cache)
                if blob['content']['proposalRef'] == c['headRef']:
                    facts['evaluationCount'] += 1
                    response = blob['content']['response']
                    facts['evaluation'] = dict(ref=ref, at=blob['at'], writer=blob['writer'],
                        proposalRef=blob['content']['proposalRef'],
                        technical=response.get('technical'), ruleResults=response.get('ruleResults'))
        except (ds.DraftError, OSError) as exc:
            facts['evaluation'] = None
            facts['evaluationError'] = getattr(exc, 'code', 'EVIDENCE_UNAVAILABLE')
    if c['approved']:
        approved = read(d, c, c['approved'], cache=cache)['content']
        value['approvedProposal'] = approved['proposalRef']
        if not MCP_READ.get():
            value['approvedMaterial'] = read(d, c, approved['proposalRef'], cache=cache)['content']['effective']
        try:
            from .project_saved_decision import design as saved_design,dependencies
            saved_design(d,c,cache=cache)
            value['approvedCurrent'] = True
            evaluated=read(d,c,approved['evaluationRef'],cache=cache)['content']
            prop=read(d,c,approved['proposalRef'],cache=cache)['content']
            observations=prop.get('localObservations',{})
            priorfacts=evaluated.get('verificationBinding',{}).get('facts',[])
            value['currentDependencyState']=dependencies(plan.resolve_verification_facts(d,[(f['ref'],observations.get(f['ref']['digest']) or plan.load(d,f['ref'],cache=cache)) for f in priorfacts if f['ref']['kind']=='observation'],cache=cache))
        except (ds.DraftError, OSError) as exc:
            value['approvedProblem'] = getattr(exc, 'code', 'EVIDENCE_UNAVAILABLE')
            project_problem(value,exc,'design',prefix='approvedProblem')
    if c['headRef'] and c['headRef'] not in c['withdrawn']:
        try:
            req = request(d, c, c['headRef'], registry, cache=cache)
            review_ref = next((ref for ref in reversed(c['records']['evaluation'])
                               if read(d, c, ref, cache=cache)['content']['proposalRef'] == c['headRef']), None)
            review = read(d, c, review_ref, cache=cache) if review_ref else None
            response = review['content']['response'] if review else {}
            if not MCP_READ.get():
                value['proposal'] = req['material']['content']
                value['fixedMaterial'] = req['fixedRequest']['material']['content']['payload']
            value['reviewedScope'] = response.get('review',{}).get('report')
            value['reusedEvidence'] = response.get('reuse', [])
            rows = []
            value.update(summary=summary(d, c, req, response, review['writer'] if review else None, rows, cache=cache), requestDigest=req['requestDigest'],
                         nextAction='reviewer: independent review')
            value['summary']['dependencyDiagnostics'] = rows
            value['summary']['evaluationRef'] = review_ref
            if review:
                value['nextAction'] = 'author: repair or refresh evidence'
                latest_rows = []
                if not (value['approvedCurrent'] and approved['proposalRef']==c['headRef']):
                    clearance(d, c, c['headRef'], registry, diagnostics=latest_rows, cache=cache)
                rows[:] = latest_rows
                already = c['approved'] and approved['proposalRef'] == c['headRef'] and value['approvedCurrent']
                value.update(clearance=not already, nextAction='author: bind implementation round'
                             if already else 'Operator: approve exact design')
                if already:
                    bindings = (read(d, c, ref, cache=cache)['content'] for ref in c['rounds'].values())
                    if any(binding['approvedRef'] == c['approved']
                           and binding['proposalRef'] == approved['proposalRef']
                           and binding['effectiveDigest'] == approved['effectiveDigest']
                           for binding in bindings):
                        value['nextAction'] = 'author: use bound implementation basis'
        except (ds.DraftError, OSError) as exc:
            value['problem'] = getattr(exc, 'code', 'EVIDENCE_UNAVAILABLE')
            project_problem(value,exc,'design')
    return value


def preview(d, session, registry, *, cache=None):
    c = state(d, cache=cache)
    req, ref, response = clearance(d, c, c['headRef'], registry, cache=cache)
    if c['approved']:
        former = read(d, c, c['approved'], cache=cache)['content']
        if former['proposalRef'] == c['headRef'] and former['requestDigest'] == req['requestDigest']:
            try:
                clearance(d, c, c['headRef'], registry, former['evaluationRef'], cache=cache)
            except ds.DraftError as exc:
                if exc.code != 'DESIGN_REVIEW_STALE':
                    raise
            else:
                raise ds.DraftError('DESIGN_ALREADY_APPROVED')
    value = dict(identity=identity(d), expected=session, controlRevision=c['controlRevision'],
                 evidenceFingerprint=digest(req['evidenceFacts']),
                 requestDigest=req['requestDigest'], proposalRef=c['headRef'], evaluationRef=ref,
                 effectiveDigest=req['material']['content']['effectiveDigest'], summary=summary(d, c, req, response, read(d, c, ref, cache=cache)['writer'], cache=cache))
    return dict(value, previewDigest=digest(value), operationId=str(uuid.uuid4()))


from .project_source_scan import effect_guard


@effect_guard
@diagnosed('/previewDigest','exact-preview','current exact Design preview and native confirmation','operator',path_base='arguments')
def confirm(d, session, registry, p, *, cache=None):
    c = state(d, cache=cache)
    prior = c['operations'].get(p['operationId'])
    if prior:
        ds.need(prior['writer'] == 'Operator/native' and prior['inputDigest'] == p['previewDigest'],
                'OPERATION_CONFLICT')
        ds.effect_committed()
        return dict(resultRef=prior['resultRef'], replayed=True)
    current = preview(d, session, registry, cache=cache)
    ds.need(current['previewDigest'] == p['previewDigest'], 'NATIVE_PREVIEW_STALE')
    ref = save(d, c, 'approval', p, 'Operator/native', c['approved'], cache=cache)
    c['approved'] = ref
    return publish_receipt(d, c, p['operationId'], 'Operator/native', p['previewDigest'], ref, cache=cache)


@effect_guard
def operate(d, session, op, args, context, registry, cancelled=None, *, cache=None):
    ds.need(holds_lock(d.lockpath), 'LOCK_REQUIRED')
    c = state(d, cache=cache)
    if op == 'design_read':
        value = view(d, session, context, registry, cache=cache)
        if 'operationId' in args:
            ds.uid(args['operationId'])
            value['receipt'] = c['operations'].get(args['operationId'])
        if 'readView' in args:
            from .project_completion_read import project
            return project(value,args['readView'],args.get('readPage'))
        if 'readPage' in args:
            return page(value, args['readPage'])
        if MCP_READ.get() and len(ds.encode(value)) > 8192:
            from .project_diagnostics import metadata
            return dict(metadata(value),designExpected=value['designExpected'], proposalRef=c['headRef'],
                        approvedRef=c['approved'], nextAction=value['nextAction'],
                        clearance=value['clearance'], page=page(value)['page'],
                        receipt=value.get('receipt'))
        return value
    if op == 'design_history':
        refs = [ref for kind in KINDS for ref in c['records'][kind]]
        start = args['cursor'] or 0
        ds.integer(start, 0)
        return dict(refs=refs[start:start+20], nextCursor=start+20 if start+20 < len(refs) else None)
    if op in ('design_resolve', 'design_review_request'):
        value = (read(d, c, args['reference'], cache=cache) if op == 'design_resolve'
                 else request(d, c, c['headRef'], registry, cache=cache))
        if op == 'design_resolve' and not MCP_READ.get() and args['reference']['kind'] == 'binding':
            binding = value['content']
            approved = read(d, c, binding['approvedRef'], 'approval', cache=cache)['content']
            ds.need(binding['proposalRef'] == approved['proposalRef'] and
                    binding['effectiveDigest'] == approved['effectiveDigest'], 'ROUND_BASIS_CONFLICT')
        if 'readView' in args:
            from .project_completion_read import project
            return project(value,args['readView'],args.get('readPage'))
        return page(value, args.get('readPage')) if MCP_READ.get() or 'readPage' in args else value
    ds.need(context is not None, 'UNAUTHENTICATED')
    writer = registry.verify(context, op)
    key = lineage.key(writer)
    from .project_file_input import fingerprint_body, materialize as materialize_file
    oid = args['operationId']
    ds.uid(oid)
    fingerprint = digest(dict(operation=op, **fingerprint_body(args), writer=writer))
    prior = c['operations'].get(oid)
    if prior:
        ds.need(prior['writer'] == key and prior['inputDigest'] == fingerprint, 'OPERATION_CONFLICT')
        ds.effect_committed()
        return dict(resultRef=prior['resultRef'], replayed=True)
    ds.need(args['expected'] == plan.expected(d, session, c, context, cache=cache), 'STALE')
    args=materialize_file(op,args);payload=args['payload']
    if op == 'design_submit':
        proposal = build(d, c, payload, writer, registry, cache=cache)
        ref = save(d, c, 'proposal', proposal, writer, c['headRef'], cache=cache)
        c['headRef'] = ref
    elif op == 'design_withdraw':
        ds.exact(payload, ('reason',))
        plan.detail(payload['reason'])
        head = c['headRef']
        ds.need(head and head not in c['withdrawn'])
        if c['approved']:
            ds.need(read(d, c, c['approved'], cache=cache)['content']['proposalRef'] != head, 'APPROVED_DESIGN')
        c['withdrawn'].append(head)
        ref = save(d, c, 'withdrawal', dict(proposalRef=head, **payload), writer, cache=cache)
    elif op == 'design_evaluate':
        req = request(d, c, c['headRef'], registry, cache=cache)
        req=review_evidence(d,req,payload,cache=cache)
        validate_response(req, payload)
        reviewer(d, req, writer, registry, payload, False, cache=cache)
        bound=result_binding(req,payload,writer)
        checked=verification.check_evidence(payload.get('evidenceChecks',[]),req['evidenceFacts'],results=bound['results'],reviewer=writer)
        binding=dict(verificationVersion=2,identityVersion=1,results=bound['results'],issues=bound['issues']+checked['issues'],facts=req['evidenceFacts'])
        from .project_cross_installation import assess
        auth,_=registry.load();assurance=assess(req,auth,payload,attribution.chain(auth,writer,req['lineage']['contributors']))
        ref = save(d, c, 'evaluation', dict(proposalRef=c['headRef'], response=payload,verificationBinding=binding,independenceAssurance=dict(assurance,writer=writer)), writer, cache=cache)
    elif op == 'design_bind_round':
        ds.exact(payload, ('roundId', 'approvedRef'))
        ds.uid(payload['roundId'])
        require(c['approved'] and payload['approvedRef'] == c['approved'],'/payload/approvedRef','current-approval','exact current Design approval','DESIGN_APPROVAL_STALE',nextActor='author')
        approved = read(d, c, c['approved'], cache=cache)['content']
        from .project_saved_decision import design as saved_design
        saved_design(d,c,cache=cache)
        ref = c['rounds'].get(payload['roundId'])
        if ref:
            require(read(d, c, ref, cache=cache)['content']['approvedRef'] == c['approved'],'/payload/roundId','round-binding','existing round bound to the same Design approval','ROUND_BASIS_CONFLICT',nextActor='author')
        else:
            ref = save(d, c, 'binding', dict(payload, proposalRef=approved['proposalRef'],
                       effectiveDigest=approved['effectiveDigest']), writer, cache=cache)
            c['rounds'][payload['roundId']] = ref
    else:
        raise ds.DraftError('UNKNOWN_OPERATION')
    return publish_receipt(d, c, oid, key, fingerprint, ref, cancelled, cache=cache)
