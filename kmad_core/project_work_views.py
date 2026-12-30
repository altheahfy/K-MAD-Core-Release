"""Bounded read projections of common records; never writes state."""
import copy
from . import draft_store as ds
from .project_work import check, GATES, PREVIOUS
from .project_work_store import RecordUnavailable, IntegrityError, unavailable


STRATEGY_PLAN_GUIDE = 'plan/strategy-feedback'


def strategy_plan_guide_candidate(store, role):
    """Return whether the saved Plan candidate exists, or None outside this advisory route."""
    if role != 'strategy' or not store.d.document.get('adoptionRef'):
        return None
    try:
        manifest = store.manifest
        outcome_ref = manifest['domainRefs'].get('outcome')
        decision_ref = manifest['decisionRefs'].get('outcome')
        if not outcome_ref or not decision_ref:
            return None
        outcome = store.resolve(outcome_ref)
        if outcome.get('status') != 'ACTIVE' or outcome.get('decisionRef') != decision_ref:
            return None
        if store.resolve(decision_ref).get('operatorConfirmed') is not True:
            return None
        plan_decision = manifest['decisionRefs'].get('plan')
        if plan_decision and store.resolve(plan_decision).get('basis', {}).get('outcome') == decision_ref:
            return None
        plan_ref = manifest['subjectHeads'].get('plan')
        if not plan_ref:
            return False
        plan = store.resolve(plan_ref)
        if plan.get('stage') != 'plan' or plan.get('basis', {}).get('outcome') != decision_ref:
            return None
        return plan.get('action') != 'withdraw'
    except ds.DraftError:
        # An advisory read must never change the normal read's result or diagnostics.
        return None


def strategy_plan_work_next_action(owner, default):
    from .project_work_outcome import status

    role = owner.context.role if owner.context else None
    has_plan = strategy_plan_guide_candidate(owner.store, role)
    if has_plan is None:
        return default
    try:
        outcome = status(owner)
    except ds.DraftError:
        # Only the extra read for the hint is optional; normal reads keep their errors.
        return default
    if not outcome['current']:
        if outcome['basisState'] == 'REVIEW_REQUIRED':
            return (
                '採用Outcomeの基礎に再確認が必要です。通常の一覧（kmad_draft_list）のOutcome表示で理由を確認し、'
                '本人の判断で正規の再確認・置換を行うまで、Plan協議・提出依頼・FIX案内を保留してください。'
            )
        return (
            '採用Outcomeの現在性を確認できません。'
            '通常の一覧（kmad_draft_list）のOutcome表示で状態と理由を確認してください。'
        )
    if has_plan:
        purpose = (
            '次の進め方を答える前に、『Sと本人のPlan協議・所見処置』と現行Plan案を読んでください。'
            '通常一覧のPlan投影と、対象版の読戻しで基礎・条件の問題を確認し、問題があれば既存手順で先に処置してください。'
            '現在有効な案について、仕組みの本人協議が済んだかを確認してください。'
        )
    else:
        purpose = (
            '採用Outcomeと業務ガイドの『Sと本人のPlan協議・所見処置』を読み、'
            'Aへ原案を依頼する前に本人と利用フローを協議してください。'
        )
    return f'kmad_read_matrix_guide({{section:"{STRATEGY_PLAN_GUIDE}"}})。{purpose}\n{default}'


def completion_retention(owner):
    """Optional historical projection. Never participates in admission or writes."""
    key=ds.digest(owner.m)
    cached=getattr(owner,'_completion_retention_cache',None)
    if cached and cached[0]==key:return copy.deepcopy(cached[1])
    ref=owner.m['decisionRefs'].get('completion')
    result=dict(availability='not-recorded',savedComplete=False,sameCycle=None,
        classification='not-recorded',completionDecisionRef=ref,feedbackDecisionRef=None,
        assessmentBeforeRef=None,assessmentAfterRef=None,stageDecisions={},
        differences=[],issues=[],nextAction='current-work')
    diagnostic_ref=ref

    def saved(r,stage):
        nonlocal diagnostic_ref
        diagnostic_ref=r
        d=owner.store.resolve(r)
        if d.get('sourceClass')=='historical' and d.get('subjectRef') is None and 'evaluationRefs' not in d:
            result.update(availability='available',savedComplete=None,classification='unknown',nextAction='read-history',
                issues=[dict(code='RETENTION_HISTORICAL_BINDING_UNKNOWN',path='/retainedCompletion',ref=r,
                    checkPurpose='record',recovery=dict(operation='history_read'))])
            return None
        ds.need(d.get('subjectRef') is not None and 'evaluationRefs' in d,'SAVED_APPROVAL_BINDING_UNAVAILABLE')
        d=owner._saved_decision(r);s=owner.store.resolve(d['subjectRef'])
        ds.need(d['stage']==stage and s['projectId']==owner.store.project,'SAVED_APPROVAL_BINDING_UNAVAILABLE')
        # Includes adopted documents, exact evaluations, reasons and saved results;
        # formal parents are followed explicitly below, not expanded as live proof.
        owner._record_evidence(r)
        for row in d.get('conditionResults',[]):
            value=row['result'] if isinstance(row.get('result'),dict) else row
            matches=[c for c in d['conditions'] if c['conditionId']==value['conditionId']]
            ds.need(len(matches)==1 and matches[0]['conditionDigest']==value['conditionDigest'],'SAVED_APPROVAL_BINDING_UNAVAILABLE')
        return d,s

    def derive():
        nonlocal diagnostic_ref
        if not ref:return
        chain={};subjects={};r=ref;seen=set()
        for stage in (*reversed(GATES),'outcome'):
            diagnostic_ref=r
            ds.need(r is not None and ds.digest(r) not in seen and len(seen)<64,'REFERENCE_CYCLE')
            seen.add(ds.digest(r));value=saved(r,stage)
            if value is None:return
            d,s=value;chain[stage]=(r,d);subjects[stage]=s
            if stage!='outcome':r=d['basis'].get(PREVIOUS[stage])
        outcome_ref=chain['outcome'][0];round_id=subjects['completion'].get('roundId')
        for stage in GATES:
            s=subjects[stage]
            ds.need(s.get('outcomeRef')==outcome_ref and
                (s.get('roundId') is None or round_id is None or s['roundId']==round_id),'SAVED_APPROVAL_BINDING_UNAVAILABLE')
        result.update(availability='available',savedComplete=True,sameCycle=all(
            owner.m['decisionRefs'].get(stage)==r and (stage=='outcome' or owner.m['subjectHeads'].get(stage)==d['subjectRef'])
            for stage,(r,d) in chain.items()),classification='changed',nextAction='inspect-change',
            stageDecisions={stage:dict(decisionRef=chain[stage][0],subjectRef=chain[stage][1]['subjectRef'],
                evaluationRefs=chain[stage][1]['evaluationRefs']) for stage in GATES})
        if not result['sameCycle']:
            result['differences']=[dict(path='/decisionRefs',kind='cycle-changed')];return
        is_current=owner.basis_current(ref)
        result['classification']='current' if is_current else 'changed'
        if is_current:result['nextAction']='current-work'
        else:result['differences']=[dict(path='/basis/'+name,kind='basis-changed',before=basis,
            after=owner.m['domainRefs'].get(name) if name in ('matrix','assessment') else owner.m['decisionRefs'].get(name))
            for _,d in chain.values() for name,basis in d['basis'].items()
            if basis!=(owner.m['domainRefs'].get(name) if name in ('matrix','assessment') else owner.m['decisionRefs'].get(name))]
        a1_ref=owner.m['domainRefs'].get('assessment')
        if not a1_ref:return
        diagnostic_ref=a1_ref;a1=owner.store.resolve(a1_ref)
        f_ref=a1.get('decisionRef')
        if f_ref is None:return
        diagnostic_ref=f_ref;f=owner.store.resolve(f_ref)
        if f.get('stage')!='feedback':return
        value=saved(f_ref,'feedback')
        if value is None:return
        f,fs=value;a0_ref=f['basis'].get('assessment')
        result.update(assessmentBeforeRef=a0_ref,assessmentAfterRef=a1_ref)
        if (f['basis'].get('completion')!=ref or a1.get('parentRef')!=a0_ref or
                owner.m['decisionRefs'].get('feedback')!=f_ref or fs.get('outcomeRef')!=outcome_ref or
                (fs.get('roundId') is not None and round_id is not None and fs['roundId']!=round_id)):return
        diagnostic_ref=a0_ref;a0=owner.store.resolve(a0_ref)
        matrix_ref=owner.m['domainRefs'].get('matrix')
        if not matrix_ref or any(x!=matrix_ref for x in (a0['content']['matrixRef'],a1['content']['matrixRef'],f['basis'].get('matrix'))):return
        diagnostic_ref=matrix_ref;matrix=owner.store.resolve(matrix_ref)
        before=a0['content']['collection'];after=a1['content']['collection']
        from .project_work_domain import parsed
        from .assessments import CellRecord
        document=parsed(owner,fs,'feedback')
        if document.get('matrixRef')!=matrix_ref:return
        entries=document.get('entries');ds.need(isinstance(entries,list),'SAVED_FEEDBACK_BINDING_UNAVAILABLE')
        if {k:v for k,v in before.items() if k!='cells'}!={k:v for k,v in after.items() if k!='cells'}:return
        if set(before['cells'])!=set(after['cells']):return
        changed={};seen_cells=set()
        for row in entries:
            k=row['key']
            if k in seen_cells or k not in before['cells']:return
            seen_cells.add(k);old=before['cells'][k];new=after['cells'][k]
            if (row['cellIdentity']!=matrix['state']['cellIdentities'].get(k) or row['expectedRevision']!=old['revision'] or
                    new['revision']!=old['revision']+1):return
            from .assessments import AssessmentValidationError
            expected=CellRecord.from_dict(new)
            try:expected.validate(k)
            except AssessmentValidationError:ds.need(False,'SAVED_FEEDBACK_BINDING_UNAVAILABLE')
            if new!=expected.to_dict() or any(new.get(field,'')!=row.get(field,'') for field in ('status','reason','gap')):return
            changed[k]=dict(path='/assessment/cells/'+k,kind='feedback-assessment',before=old['revision'],after=new['revision'])
        if any(before['cells'][k]!=after['cells'][k] for k in before['cells'] if k not in seen_cells):return
        diagnostic_ref=owner.m['domainRefs'].get('outcome');outcome=owner.store.resolve(diagnostic_ref)
        accepted=outcome['acceptedBasis']
        if outcome['decisionRef']!=outcome_ref or outcome.get('status')!='ACTIVE':return
        if accepted['origin']=='matrix':
            if (accepted['matrixRef']!=matrix_ref or accepted['definitionDigest']!=ds.digest(matrix['content']) or
                    accepted['bindingRevision']!=before['bindingRevision']):return
            from .project_decisions import cell_ref
            state=dict(matrix['state'],source=matrix['content'],assessments=before)
            if any(cell!=cell_ref(state,cell['key']) for cell in accepted['cells']):return
        # Every formal difference must be this exact Assessment update.
        for _,d in chain.values():
            for name,basis in d['basis'].items():
                current=owner.m['domainRefs'].get(name) if name in ('matrix','assessment') else owner.m['decisionRefs'].get(name)
                if basis!=current and not (name=='assessment' and basis==a0_ref):return
        result['differences']=list(changed.values())
        # Only declared evidence leaves get today's Target checks; citations stay records.
        evidence=[]
        # Earlier approved stages are historical records, including their evidence.
        # Only this terminal judgment/Feedback supplies the current proof boundary.
        for _,d in [chain['completion'],(f_ref,f)]:
            for er in d['evaluationRefs']:evidence.extend(owner.store.resolve(er).get('evidenceRefs',[]))
            for row in d.get('conditionResults',[]):
                value=row['result'] if isinstance(row.get('result'),dict) else row
                if d['stage']=='feedback' or any(c['conditionId']==value['conditionId'] and c['due']==d['stage'] for c in d['conditions']):
                    evidence.extend(value.get('evidenceRefs',[]))
        for er in {ds.digest(e):e for e in evidence}.values():
            dep=owner.dependency(er,purpose='evidence')
            if not dep['available']:
                result.update(classification='changed' if dep.get('dependencyState')=='changed' else 'unknown',
                    nextAction='inspect-change',issues=dep.get('issues',[]));return
        result.update(classification='current' if is_current else 'assessment-only',
            feedbackDecisionRef=f_ref,nextAction='strategy')

    try:derive()
    except ds.DraftError as exc:
        # This boundary encloses only the optional derivation, never its callers.
        result.update(availability='unavailable',savedComplete=None,sameCycle=None,classification='unknown',
            stageDecisions={},feedbackDecisionRef=None,nextAction='read-history',issues=[dict(
                code=exc.code,path='/retainedCompletion',ref=getattr(exc,'ref',None) or getattr(exc,'reference_ref',None) or diagnostic_ref,
                checkPurpose='record',recovery=dict(operation='history_read'))])
    owner._completion_retention_cache=(key,copy.deepcopy(result))
    return result


def retained_stage(value,stage):
    r=value.get('retainedCompletion') or {};saved=r.get('stageDecisions',{}).get(stage,{})
    return (value.get('availability')=='available' and not value.get('withdrawn') and
        r.get('availability')=='available' and r.get('savedComplete') is True and r.get('sameCycle') is True and
        r.get('completionDecisionRef')==r.get('stageDecisions',{}).get('completion',{}).get('decisionRef') and
        r.get('classification')=='assessment-only' and saved.get('decisionRef')==value.get('decisionRef') and
        saved.get('subjectRef')==value.get('proposalRef')==value.get('adoptedSubjectRef'))


def history(owner, args):
    filters = dict(args.get('filter', {}))
    for k in ('id', 'stage'):
        if k in args:
            check(k not in filters or filters[k] == args[k], '/'+k, 'same value as filter.'+k)
            filters[k] = args[k]
    digest = (owner.d.document.get('commonStateRef') or {}).get('digest')
    legacy=not any(k in args for k in ('id','stage','filter')) and 'filterDigest' not in args.get('cursor',{})
    cursor = args.get('cursor') or dict(offset=0, manifestDigest=digest, filterDigest=ds.digest(filters))
    check(cursor.get('manifestDigest') == digest and (legacy or cursor.get('filterDigest') == ds.digest(filters)),
          '/cursor', 'same manifest and normalized filters', 'STALE')
    offset = cursor['offset']; total = owner.store.record_count(); items = []; missing=[]; size = 0
    for row in owner.store.records(offset,100,display=True):
        if row.get('availability')=='unavailable':
            item=dict(row,match='unknown');n=len(ds.encode(item))
            if (items or missing) and size+n>192*1024:break
            offset+=1;missing.append(item);size+=n
            if len(items)+len(missing)>=min(args.get('limit',20),20):break
            continue
        ref = row['ref']; body = owner.store.resolve(ref)
        subject = owner.store.resolve(body['subjectRef']) if body.get('subjectRef') else body
        values = dict(kind=ref['kind'], id=ref['id'], stage=subject.get('stage'),
                      roundId=subject.get('roundId'), outcomeRef=subject.get('outcomeRef') or subject.get('basis',{}).get('outcome'))
        matched = all(values.get(k) == v for k, v in filters.items())
        item = dict(ref=ref, stage=values['stage'], roundId=values['roundId'])
        if ref['kind'] in ('subject','evaluation'):item['currentness']='not-checked'
        if matched:
            try:item.update(review_state(owner,ref,body))
            except RecordUnavailable as exc:item.update(availability='unavailable',issues=[unavailable(exc)])
        if len(ds.encode(body)) <= 16384:
            item['body'] = body
        else:
            item['bodyAvailableByRef'] = True
        if matched and (items or missing) and size+len(ds.encode(item)) > 192*1024:
            break  # This row remains at the cursor for the next page.
        offset += 1
        if matched:
            items.append(item); size += len(ds.encode(item))
            if len(items)+len(missing) >= min(args.get('limit', 20), 20):
                break
    next_cursor=dict(offset=offset,manifestDigest=digest)
    if not legacy:next_cursor['filterDigest']=ds.digest(filters)
    return dict(items=items, unavailableRows=missing,total=total if legacy else None,
                nextCursor=next_cursor if offset < total else None)


def review_state(owner,ref,body):
    """Display-only derivation; primary record failures still escape."""
    if 'planAgreement' in body and ref['kind']=='evaluation':return {}
    if ref['kind'] not in ('subject','evaluation'):return {}
    subject=ref if ref['kind']=='subject' else body['subjectRef']
    prior=owner.required_prior(subject)
    evaluation=owner.latest(subject) if ref['kind']=='subject' else ref
    result=dict(requiredPriorEvaluationRef=prior)
    if evaluation:
        result['eligibility']=owner.evaluation_eligibility(evaluation)
        result['currentness']=result['eligibility']['currentness']
    return result


def stage_views(owner):
    result = {}
    for stage in GATES:
        state={}
        try:result[stage]=stage_view(owner,stage,state)
        except RecordUnavailable as exc:
            state.update(unavailable(exc),clearance=None,current=None,
                proposalCurrent=None,parentCurrent=None,issues=[unavailable(exc)])
            result[stage]=state
    retention=completion_retention(owner)
    for value in result.values():value['retainedCompletion']=copy.deepcopy(retention)
    return result


def stage_view(owner,stage,state):
        proposal = owner.m['subjectHeads'].get(stage)
        decision = owner.m['decisionRefs'].get(stage)
        adopted = owner.store.resolve(decision) if decision else None
        body = owner.store.resolve(proposal) if proposal else None
        evaluations={kind:owner.latest(proposal,kind) for kind in ('a-check','b-check','independent-review','strategy-feedback')} if proposal else {}
        verdicts={kind:owner.store.resolve(ref).get('verdict','NOT_RUN') for kind,ref in evaluations.items() if ref}
        evaluation=owner.latest(proposal) if proposal else None
        evaluation_body=owner.store.resolve(evaluation) if evaluation else None
        state.update(proposalRef=proposal,decisionRef=decision,evaluations=evaluations,verdicts=verdicts,
            evaluationRef=evaluation,evaluationVerdict=evaluation_body.get('verdict') if evaluation_body else None,
            adoptedSubjectRef=adopted['subjectRef'] if adopted else None,
            evaluationRefs=adopted.get('evaluationRefs',[]) if adopted else [],
            roundId=body.get('roundId') if body else None,outcomeRef=body.get('outcomeRef') if body else None,
            evaluationStates={kind:dict(ref=ref,availability='not-checked',storedVerdict=verdicts.get(kind),usableForClearance=None) for kind,ref in evaluations.items()})
        review=owner.condition_review(proposal,evaluation_body,evaluation) if proposal else None
        binding=owner.subject_binding_issues(proposal) if proposal else []
        if review and binding:review.update(satisfied=False,issues=review['issues']+binding)
        current=bool(decision and owner.basis_current(decision))
        current_decision=decision if current and adopted['subjectRef']==proposal else None
        admission=owner.read_clearance(proposal,current_decision) if proposal else {}
        parent=owner.m['decisionRefs'].get(PREVIOUS[stage])
        states={}
        for kind,ref in evaluations.items():
            if not ref:states[kind]=dict(ref=None,availability='absent',storedVerdict=None,usableForClearance=None,issues=[])
            else:
                eligibility=owner.evaluation_eligibility(ref)
                states[kind]=dict(ref=ref,availability='available',storedVerdict=verdicts[kind],
                    usableForClearance=eligibility['usableForClearance'],issues=eligibility['issues'])
        view = dict(readContract=2,availability='available',evaluationStates=states,evaluations=evaluations,verdicts=verdicts,evaluationRef=evaluation,evaluationVerdict=evaluation_body.get('verdict') if evaluation_body else None,proposalRef=proposal, withdrawn=bool(body and body.get('action') == 'withdraw'),
                             conditionDefinitionReview=review,
                             proposalCurrent=bool(proposal and not binding),clearance=admission.get('clearance'),
                             issues=admission.get('issues',[]),pendingFuture=admission.get('pendingFuture',[]),
                             operatorCheckCount=len(admission.get('operatorChecks',[])),
                             operatorChecks=admission.get('operatorChecks',[]),
                             parentStage=PREVIOUS[stage],parentCurrent=bool(parent and owner.basis_current(parent)),
                             decisionRef=decision, adoptedSubjectRef=adopted['subjectRef'] if adopted else None,
                             current=current,
                             roundId=body.get('roundId') if body else None,
                             outcomeRef=body.get('outcomeRef') if body else None,
                             evaluationRefs=adopted.get('evaluationRefs', []) if adopted else [])
        if proposal and stage in GATES:
            view.update(owner.approval_history(proposal))
        if 'clearanceMeaning' in admission:
            view['clearanceMeaning'] = admission['clearanceMeaning']
        return view


def comparisons(owner):
    from .project_work_domain import matrix_state, prepare, parsed
    try:current = matrix_state(owner);matrix_error=None
    except RecordUnavailable as exc:current=None;matrix_error=unavailable(exc)
    result = []
    for stage in ('matrix-revision', 'assessment', 'feedback'):
        ref = owner.m['subjectHeads'].get(stage)
        if not ref:
            continue
        row = dict(stage=stage, subjectRef=ref, valid=False)
        try:
            body = owner.store.resolve(ref)
            adopted = owner.decision_status(ref)
            if body.get('action') == 'withdraw' or adopted.get('approvalRecorded'):
                continue
            if matrix_error:
                row.update(matrix_error);result.append(row);continue
            value = prepare(owner, stage, body, owner.d.document)
            row.update(valid=True, before=current['assessments'] if current else None,
                       after=value['assessments'], mapping=value.get('mapping', []),
                       beforeMatrix=current['source']['content'] if current else None,
                       afterMatrix=value['source']['content'])
            if stage != 'matrix-revision':
                row['entries'] = parsed(owner, body, stage)['entries']
            # Presentation cannot grant admission; stale direct basis remains visible.
            row['issues'] = owner.clearance(ref)['issues']
            row['valid'] = not any(i['path']==prefix or i['path'].startswith(prefix+'/')
                for i in row['issues'] for prefix in ('/basis','/documents','/adoptedMaterials'))
        except RecordUnavailable as exc:
            row.update(unavailable(exc),valid=False)
        except IntegrityError:raise
        except (ds.DraftError, ValueError, KeyError, TypeError) as exc:
            # D2-m1: stale/invalid proposal content is a normal comparison state.
            row.update(valid=False,reason=getattr(exc, 'code', 'PROPOSAL_UNAVAILABLE'))
        result.append(row)
    return result
