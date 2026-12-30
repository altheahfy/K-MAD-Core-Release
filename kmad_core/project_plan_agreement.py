"""Exact, role-owned Plan agreement records and pre-FIX eligibility."""
from . import draft_store as ds
from .project_lineage import key as actor_key
from .project_plan_validation import require
from .project_work_store import RecordUnavailable

AGREEMENT = 'plan-strategic-agreement'
BINDING = 'plan-agreement-binding'
TEXT_LIMIT = 1024 * 1024
RECOVERY = {
    'basis-mismatch': ('author', '現行のPlan案とOutcomeの基礎を確認してください。'),
    'agreement-missing': ('strategy', 'Sが現行案を本人と協議し、協議結果を登録してください。'),
    'agreement-changed': ('author', 'Sの最新の協議結果を確認し、現行Planに結合してください。'),
    'agreement-withdrawn': ('strategy', 'Sが協議結果を撤回しました。必要な協議を行い、結果を登録してください。'),
    'binding-missing': ('author', 'AがPlan・AC・試験計画への反映を登録し、現行案に結合してください。'),
    'writer-unqualified': ('operator', '協議結果または反映記録の担当資格を確認してください。'),
    'unavailable': ('author', '協議結果または反映記録を読み取れません。対象の参照と保存状態を確認してください。'),
}


def plan_is_current(owner, ref, body):
    outcome = owner.m['decisionRefs'].get('outcome')
    return bool(ref['kind'] == 'subject' and body.get('stage') == 'plan'
                and owner.m['subjectHeads'].get('plan') == ref and body.get('action') != 'withdraw'
                and outcome and body.get('outcomeRef') == outcome
                and body.get('basis', {}).get('outcome') == outcome and owner.basis_current(outcome))


def fixed(owner):
    ref = owner.m['decisionRefs'].get('plan')
    return owner.store.resolve(ref) if ref else {}


def require_unfixed(owner, ref):
    decision = fixed(owner)
    refs = (decision.get('subjectRef'), decision.get('planAgreement', {}).get('discussedSubjectRef'))
    require(ref not in refs, '/payload/subjectRef', 'plan-agreement', 'PlanはFIX済みです。必要な変更は正式なPlan改訂で扱ってください。', 'ALREADY_APPROVED')


def prose(owner, content, path):
    if 'ref' in content:
        require(content['ref']['kind'] == 'material', path, 'plan-agreement', '既存の不変資料の完全Refを指定してください。')
        owner.require_record(content['ref'], path + '/ref')
    value = owner.document_content(content)
    require(isinstance(value, str) and bool(value.strip()), path, 'plan-agreement', '協議結果または反映の非空の本文が必要です。')
    require(len(value.encode('utf-8')) <= TEXT_LIMIT, path, 'encodedSize', '既存の本文上限 1 MiB UTF-8', 'SIZE_LIMIT')
    return value


def record(owner, payload):
    from .project_work import now, uid
    candidate = payload['subjectRef']
    body = owner.store.resolve(candidate)
    action = payload['planAgreement']['action']
    require(owner.context.role == 'strategy' and payload['evaluationKind'] == 'strategy-feedback',
            '/payload/planAgreement', 'plan-agreement', '認証済みSのPlan協議結果だけを登録できます。', 'ROLE_DENIED')
    require(set(payload) <= {'subjectRef', 'evaluationKind', 'judgment', 'planAgreement', 'evidenceRefs'},
            '/payload/planAgreement', 'plan-agreement', '協議結果にはjudgmentと任意の根拠Refを指定してください。')
    require_unfixed(owner, candidate)
    previous = owner.store.lookup(AGREEMENT, candidate)
    prior = owner.store.resolve(previous) if previous else {}
    current = plan_is_current(owner, candidate, body)
    if action == 'withdraw' and not current:
        head = owner.m['subjectHeads'].get('plan')
        attached = owner.store.lookup(BINDING, head) if head else None
        if attached:
            current = (owner.store.resolve(attached).get('discussedSubjectRef') == candidate
                       and plan_is_current(owner, head, owner.store.resolve(head)))
            if current:
                require_unfixed(owner, head)
    require(current and body.get('action') != 'withdraw', '/payload/subjectRef', 'plan-agreement',
            '現行の未FIX Plan案を参照してください。撤回はその案に結合した原案にも行えます。', 'STALE')
    if action == 'record':
        require(not owner.subject_binding_issues(candidate), '/payload/subjectRef', 'plan-agreement',
                '現行原案の基礎、条件または資料を処置してください。', 'BASIS_REVISION_REQUIRED')
    if action == 'withdraw':
        require(prior.get('planAgreement', {}).get('action') == 'record', '/payload/planAgreement',
                'plan-agreement', '撤回できる現行の協議結果がありません。', 'STALE')
    prose(owner, payload['judgment'], '/payload/judgment')
    for ref in payload.get('evidenceRefs', ()):
        owner.require_record(ref, '/payload/evidenceRefs')
    same_writer = bool(previous and actor_key(prior['writer']) == owner.actor)
    value = dict(payload, id=previous['id'] if same_writer else uid(),
                 revision=previous['revision'] + 1 if same_writer else 1,
                 previousEvaluationRef=previous, writer=owner.writer, createdAt=now(),
                 outcomeRef=body['outcomeRef'])
    ref = owner.store.record('evaluation', value)
    owner.store.remember(AGREEMENT, candidate, ref)
    return dict(agreementRef=ref, evaluationRef=ref)


def bind(owner, payload, before, after):
    from .project_work import now, uid
    require(owner.context.role == 'author', '/payload/planAgreementRef', 'plan-agreement',
            '認証済みAのPlanの提出または結合が必要です。', 'ROLE_DENIED')
    require_unfixed(owner, after)
    require(before == after or before is not None, '/payload/planAgreementRef', 'plan-agreement',
            '先に原案を提出し、Sの協議結果を登録してください。', 'BASIS_REQUIRED')
    subject = owner.store.resolve(after)
    review_ref = payload['planAgreementRef']
    review = owner.store.resolve(review_ref)
    base = review.get('subjectRef')
    active = base and owner.store.lookup(AGREEMENT, base)
    require(review_ref['kind'] == 'evaluation' and active == review_ref and review['planAgreement']['action'] == 'record',
            '/payload/planAgreementRef', 'plan-agreement', '現行の未撤回の協議結果を指定してください。', 'BASIS_REQUIRED')
    provisional = after != before
    valid_base = base == before or base == after
    require(valid_base and (not provisional or subject.get('previousSubjectRef') == before)
            and plan_is_current(owner, after, subject) and review['outcomeRef'] == subject['outcomeRef'],
            '/payload/planAgreementRef', 'plan-agreement', '現行原案または同時に提出する直接の改訂に結合してください。', 'STALE')
    require(not owner.subject_binding_issues(after), '/payload/subjectRef', 'plan-agreement',
            '現行案の基礎、条件または資料を処置してください。', 'BASIS_REVISION_REQUIRED')
    require(not owner.registry or owner._saved_evaluator_valid(review), '/payload/planAgreementRef',
            'plan-agreement', '協議結果を登録したSの資格を確認してください。', 'ROLE_DENIED')
    require_unfixed(owner, base)
    owner.require_record(base, '/payload/planAgreementRef')
    require(owner.store.resolve(base).get('action') != 'withdraw', '/payload/planAgreementRef',
            'plan-agreement', '撤回された原案には結合できません。', 'STALE')
    prose(owner, payload['reflection'], '/payload/reflection')
    used = owner.store.lookup(BINDING, review_ref)
    if used:
        old = owner.store.resolve(used)
        require(old['subjectRef'] == after and old['reflection'] == payload['reflection']
                and owner.store.lookup(BINDING, after) == used,
                '/payload/planAgreementRef', 'plan-agreement', 'この協議結果は使用済みです。新版にはSの新しい照合結果が必要です。', 'BASIS_REQUIRED')
        return used
    value = dict(id=uid(), revision=1, createdAt=now(), sourceClass=BINDING,
                 outcomeDecisionRef=subject['outcomeRef'], discussedSubjectRef=base, subjectRef=after,
                 agreementRef=review_ref, reflection=payload['reflection'], provenance=owner.writer)
    ref = owner.store.record('material', value)
    owner.store.remember(BINDING, after, ref)
    owner.store.remember(BINDING, review_ref, ref)
    return ref


def current_binding(owner, subject, body, *, texts=False):
    if not plan_is_current(owner, subject, body):
        return dict(state='basis-mismatch')
    result = dict(subjectRef=subject)
    try:
        ref = owner.store.lookup(BINDING, subject)
        if not ref:
            agreement = owner.store.lookup(AGREEMENT, subject)
            if not agreement:
                return dict(result, state='agreement-missing')
            action = owner.store.resolve(agreement)['planAgreement']['action']
            state = 'binding-missing' if action == 'record' else 'agreement-withdrawn'
            return dict(result, state=state, agreementRef=agreement)
        entry = owner.store.resolve(ref)
        if (entry.get('sourceClass') != BINDING or entry.get('subjectRef') != subject
                or entry.get('outcomeDecisionRef') != body['outcomeRef']):
            return dict(result, state='basis-mismatch')
        base = entry['discussedSubjectRef']
        original = owner.store.resolve(base)
        agreement = entry['agreementRef']
        result.update(bindingRef=ref, agreementRef=agreement, discussedSubjectRef=base)
        if (base != subject and body.get('previousSubjectRef') != base
                or original.get('stage') != 'plan' or original.get('action') == 'withdraw'
                or original.get('outcomeRef') != body['outcomeRef']):
            return dict(result, state='basis-mismatch')
        latest = owner.store.lookup(AGREEMENT, base)
        if base != subject:
            latest = owner.store.lookup(AGREEMENT, subject) or latest
        if latest != agreement:
            reported = owner.store.resolve(latest)['planAgreement']['action'] if latest else None
            return dict(result, state='agreement-withdrawn' if reported == 'withdraw' else 'agreement-changed')
        saved = owner.store.resolve(agreement)
        if (saved.get('planAgreement', {}).get('action') != 'record' or saved.get('subjectRef') != base
                or saved.get('outcomeRef') != body['outcomeRef'] or owner.store.lookup(BINDING, agreement) != ref):
            return dict(result, state='basis-mismatch')
        if owner.registry and (not owner._saved_evaluator_valid(saved) or not owner._saved_evaluator_valid(
                dict(subjectRef=subject, evaluationKind='a-check', writer=entry['provenance']))):
            return dict(result, state='writer-unqualified')
        if texts:
            result.update(agreementText=prose(owner, saved['judgment'], '/planAgreement/assignment'),
                          reflectionText=prose(owner, entry['reflection'], '/planAgreement/reflection'))
    except RecordUnavailable as exc:
        return dict(result, state='unavailable', unavailableRef=exc.ref, code=exc.code)
    return dict(result, state='current')


def issues(owner, subject, body, evaluation=None):
    link = current_binding(owner, subject, body)
    state = link['state']
    if state != 'current':
        next_actor, message = RECOVERY[state]
        return [dict(path='/planAgreement', message=message, state=state, nextActor=next_actor)]
    if evaluation is None:
        return []
    ref = link['bindingRef']
    if evaluation.get('planAgreementBindingRef') != ref:
        return [dict(path='/planAgreementBindingRef', message='現行の提出に結合された反映記録の完全Refを指定してください。', nextActor=evaluation['writer']['role'])]
    if evaluation['evaluationKind'] == 'independent-review':
        for candidate in evaluation.get('observationRefs', ()):
            record = owner.store.resolve(candidate)
            provenance = record.get('provenance')
            if (record.get('sourceClass') == 'host-observation' and record.get('method') == 'common-record-read'
                    and provenance and actor_key(provenance) == actor_key(evaluation['writer'])
                    and record.get('content') == {'ref': ref} and record.get('observedRefs') == [ref]):
                return []
        return [dict(path='/observationRefs', message='R自身がmaterial_saveのcontent.refで現行の結合全体を取得してください。', nextActor='reviewer')]
    return []
