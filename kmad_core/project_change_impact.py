"""Change-impact admission for the four development reviews."""

from . import draft_store as ds
from .project_work_store import RecordUnavailable


CHECK_VERSION = 1
PARENTS = {'plan': 'outcome', 'design': 'plan',
           'implementation': 'design', 'completion': 'implementation'}
REQUIRED_PARENTS = {'plan': (), 'design': ('plan', 'outcome'),
                    'implementation': ('design', 'plan'),
                    'completion': ('implementation', 'design', 'plan', 'outcome')}


def applies(subject, evaluation):
    return (subject['stage'] in PARENTS
            and evaluation['evaluationKind'] == 'independent-review')


def validate_input(owner, answer):
    """Resolve caller-supplied exact refs without requiring a complete answer."""
    def content(value):
        if value and 'ref' in value:
            owner.document_content(value)

    def refs(values, path):
        for index, ref in enumerate(values):
            owner.require_record(ref, f'{path}/{index}')

    content(answer.get('scope'))
    content(answer.get('reason'))
    refs(answer.get('comparisonRefs', []), '/changeImpact/comparisonRefs')
    for index, impact in enumerate(answer.get('impacts', [])):
        path = f'/changeImpact/impacts/{index}'
        refs(impact.get('affectedRefs', []), path + '/affectedRefs')
        refs(impact.get('priorEvidenceRefs', []), path + '/priorEvidenceRefs')
        reassessment = impact.get('reassessment', {})
        if 'subjectRef' in reassessment:
            owner.require_record(reassessment['subjectRef'], path + '/reassessment/subjectRef')
        content(reassessment.get('reason'))
        refs(reassessment.get('evidenceRefs', []), path + '/reassessment/evidenceRefs')


def comparison_basis(owner, subject, evaluation, add_issue):
    """Use the saved upstream chain and explicit reuse, with no history scan."""
    required = []
    candidates = []
    stage = subject['stage']

    def resolve(ref):
        try:
            return owner.store.resolve(ref)
        except RecordUnavailable:
            add_issue('/changeImpact/comparisonRefs', 'A known comparison basis is unavailable.')
            return None

    previous = subject.get('previousSubjectRef')
    if previous:
        prior = resolve(previous)
        if (prior and prior.get('outcomeRef') == subject.get('outcomeRef')
                and prior.get('roundId') == subject.get('roundId')
                and prior.get('action') != 'withdraw'):
            required.append(previous)

    current = subject
    for parent in ('implementation', 'design', 'plan', 'outcome'):
        if parent != PARENTS.get(current.get('stage')):
            continue
        ref = current.get('basis', {}).get(parent)
        if not ref:
            add_issue('/changeImpact/comparisonRefs', 'An upstream comparison basis is missing.')
            break
        (required if parent in REQUIRED_PARENTS[stage] else candidates).append(ref)
        decision = resolve(ref)
        if not decision:
            break
        # The decision binds the exact subject (and therefore the Actual).
        current = resolve(decision['subjectRef'])
        if not current:
            break
        for document in current.get('documents', {}).values():
            resolve(document['ref'])

    if stage == 'completion':
        candidates.extend(owner.m['domainRefs'][name] for name in ('matrix', 'assessment')
                          if owner.m['domainRefs'].get(name))
    reused = list(evaluation.get('evidenceRefs', []))
    for ref in subject.get('adoptedMaterials', []):
        if ref['kind'] == 'material':
            content = (resolve(ref) or {}).get('content', {})
            if isinstance(content, dict) and 'ref' in content:
                reused.append(content['ref'])
        else:
            reused.append(ref)
    seen = {ds.digest(ref) for ref in required}
    for ref in reused:
        if ref['kind'] != 'evaluation':
            continue
        digest = ds.digest(ref)
        if digest not in seen:
            required.append(ref)
            seen.add(digest)
    return required, candidates


def assessment(owner, subject_ref, subject, evaluation, evaluation_ref=None):
    """Return current comparison eligibility and the facts bound by native preview."""
    issues = []
    checked = {}

    def issue(path, message, actor='reviewer'):
        issues.append(dict(path=path, message=message, nextActor=actor))

    required, candidates = comparison_basis(owner, subject, evaluation or {}, issue)
    answer = (evaluation or {}).get('changeImpact') or {}
    state = answer.get('state', 'unanswered')
    comparisons = answer.get('comparisonRefs', [])

    def reference(ref, path, purpose):
        key = (ds.digest(ref), purpose)
        if key not in checked:
            try:
                dep = owner.dependency(ref, purpose=purpose)
            except RecordUnavailable:
                dep = dict(available=False, dependencyState='unavailable')
            # Bind the resolved leaf identities and their applicability, without copying sources.
            fields = ('ref', 'available', 'dependencyState', 'liveChecked', 'checkPurpose')
            checked[key] = dict(ref=ref, purpose=purpose,
                                check={k: dep.get(k) for k in fields},
                                leaves=[{k: leaf.get(k) for k in fields}
                                        for leaf in dep.get('resolvedChecks', [])])
        if not checked[key]['check']['available']:
            issue(path, 'Comparison material or evidence is unavailable or has changed.')

    def content(value, path):
        if value and 'ref' in value:
            reference(value['ref'], path + '/ref', 'evidence')
            try:
                value = owner.document_content(value)
            except RecordUnavailable:
                value = None
        else:
            value = (value or {}).get('text')
        if not (value.strip() if isinstance(value, str) else value):
            issue(path, 'Record the scope or reasoning for this comparison.')

    if state in ('unanswered', 'unknown'):
        issue('/changeImpact', 'The independent reviewer must record a resolved change-impact assessment.')
    else:
        content(answer.get('scope'), '/changeImpact/scope')
        content(answer.get('reason'), '/changeImpact/reason')
        if state == 'no-comparison' and (required or comparisons):
            issue('/changeImpact/state', 'A comparison basis exists; record the comparison or explain what is unknown.')
        if state in ('impact', 'no-impact') and not comparisons:
            issue('/changeImpact/comparisonRefs', 'Record the exact versions compared.')
        comparison_ids = {ds.digest(ref) for ref in comparisons}
        if len(comparison_ids) != len(comparisons):
            issue('/changeImpact/comparisonRefs', 'Comparison references must be distinct.')
        if state in ('impact', 'no-impact') and any(ds.digest(ref) not in comparison_ids for ref in required):
            issue('/changeImpact/comparisonRefs', 'Include every required comparison basis for this stage.')
        for index, ref in enumerate(comparisons):
            path = f'/changeImpact/comparisonRefs/{index}'
            if ref == subject_ref:
                issue(path, 'The current subject cannot serve as its own comparison basis.')
            reference(ref, path, 'record')

        impacts = answer.get('impacts', [])
        if state == 'impact':
            if not impacts:
                issue('/changeImpact/impacts', 'Record at least one affected result or decision.')
            rules = {row['ruleId']: row for row in evaluation.get('ruleResults', [])}
            for index, impact in enumerate(impacts):
                path = f'/changeImpact/impacts/{index}'
                for field in ('affectedRefs', 'priorEvidenceRefs'):
                    refs = impact.get(field, [])
                    if not refs:
                        issue(path + '/' + field, 'Identify the affected prior result and its saved grounds.')
                    for pos, ref in enumerate(refs):
                        ref_path = f'{path}/{field}/{pos}'
                        if field == 'affectedRefs' and ref == subject_ref:
                            issue(ref_path, 'Identify a prior result, separate from the current subject.')
                        reference(ref, ref_path, 'record')
                _reassessment(impact.get('reassessment', {}), subject_ref, rules,
                              path + '/reassessment', issue, content, reference)
        elif impacts:
            issue('/changeImpact/impacts', 'Resolve the listed impacts under the impact state.')

    return dict(version=CHECK_VERSION, evaluationRef=evaluation_ref, state=state,
                requiredComparisonRefs=required, candidateComparisonRefs=candidates,
                comparisonRefs=comparisons, evidenceDigest=ds.digest(list(checked.values())),
                satisfied=not issues, issues=issues)


def _reassessment(result, subject, rules, path, issue, content, reference):
    if result.get('subjectRef') != subject:
        issue(path + '/subjectRef', 'The reassessment must name this exact subject version.')
    if result.get('result') != 'PASS':
        issue(path + '/result', 'A passing reassessment is required for each impact.')
    evidence = list(result.get('evidenceRefs', []))
    has_rule = False
    rule_ids = result.get('ruleIds', [])
    distinct_rules = dict.fromkeys(rule_ids)
    if len(rule_ids) != len(distinct_rules):
        issue(path + '/ruleIds', 'Reused Rule results must be distinct.')
    for rule_id in distinct_rules:
        row = rules.get(rule_id)
        if not row or row['verdict'] != 'PASS':
            issue(path + '/ruleIds', 'Reused Rule results must be PASS in this evaluation.')
            continue
        has_rule = True
        content(row['reason'], path + '/reason')
        evidence.extend(row.get('observationRefs', []))
    if result.get('reason') or not has_rule:
        content(result.get('reason'), path + '/reason')
    if not evidence:
        issue(path + '/evidenceRefs', 'Record the evidence for this reassessment.')
    for index, ref in enumerate(evidence):
        reference(ref, f'{path}/evidenceRefs/{index}', 'evidence')
