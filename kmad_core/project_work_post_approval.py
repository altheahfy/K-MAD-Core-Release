"""Request-local live read projection. Never used to decide eligibility or publish data."""
from . import draft_store as ds
from .project_work import GATES
from .project_work_store import RecordUnavailable

KINDS = ('a-check', 'strategy-feedback', 'independent-review', 'b-check')
EVENTS = (('reportedResults', 'answer', 'answerProvenance'),
          ('confirmedResults', 'confirmation', 'confirmationProvenance'))


class Incomplete(Exception):
    """Only the optional chronological or attribution evidence is incomplete."""


def require(value):
    if not value:
        raise Incomplete


def matches(row, condition):
    return (row.get('conditionId') == condition['conditionId']
            and row.get('conditionDigest') == condition['conditionDigest'])


def key(ref):
    return tuple(ref[k] for k in ('kind', 'id', 'revision', 'digest'))


class History:
    def __init__(self, owner):
        self.owner = owner
        self.store = owner.store
        self.revision = owner.m['revision']
        self.oldest = owner.m
        self.approvals = {}
        self.changes = []
        self.records = {}

    def resolve(self, ref, kind, stage=None):
        require(ref and ref['kind'] == kind)
        ident = key(ref)
        if ident not in self.records:
            self.records[ident] = self.store.resolve(ref)
        body = self.records[ident]
        require(stage is None or body.get('stage') == stage)
        return body

    def chain(self, ref, kind, parent, stage):
        seen = set()
        while ref:
            require(key(ref) not in seen)
            seen.add(key(ref))
            body = self.resolve(ref, kind, stage)
            yield ref, body
            require(parent in body)
            ref = body[parent]

    def boundary(self, decision):
        # Scan a publication interval once, even when four stages share its Work.
        while key(decision) not in self.approvals:
            now = self.oldest
            require(now.get('revision', 0) > 0)
            link = now['previousRef']
            if link:
                digest = link['digest']
                try:
                    prev = self.store.read('manifests', digest + '.json', digest)
                except ds.DraftError as exc:
                    if exc.code != 'COMMON_CONTENT_MISSING':
                        raise
                    raise Incomplete from exc
                require(prev['revision'] == now['revision'] - 1
                        and prev['projectId'] == self.store.project
                        and prev['documentId'] == now['documentId'])
            else:
                require(now['revision'] == 1)
                prev = dict(revision=0, workHeads={}, decisionRefs={})
            for stage, ref in now['decisionRefs'].items():
                if stage in GATES and ref != prev['decisionRefs'].get(stage):
                    self.approvals[key(ref)] = now
            for wid, ref in now['workHeads'].items():
                old = prev['workHeads'].get(wid)
                if old != ref:
                    self.changes.append((now, ref, old))
            self.oldest = prev
            require(prev['revision'] or key(decision) in self.approvals)
        return self.approvals[key(decision)]

    def approved_head(self, manifest, subject, kind):
        args = dict(subject=subject, kind=kind)
        root = manifest['materialRefs'].get('lookupRef')
        digest = self.store.index_get(root, ds.digest(dict(namespace='evaluation-head', key=args)))
        if digest:
            return self.store.read_blob(digest)
        return manifest['evaluationHeads'].get(self.owner.evaluation_key(subject, kind))

    def earlier_basis(self, current, prior):
        seen = set()
        while current != prior:
            require(key(current) not in seen)
            seen.add(key(current))
            decision = self.resolve(current, 'decision', 'outcome')
            require(decision.get('action') in ('reaffirm','establish','replace','cancel'))
            if decision['action'] != 'reaffirm':
                return 'different-basis'
            current = decision.get('previousDecisionRef')
            require(self.resolve(current, 'decision', 'outcome')['subjectRef'] == decision['subjectRef'])
        return 'reaffirmed'

    def view(self, subject, detail):
        result = {}
        try:
            body = self.resolve(subject, 'subject')
            stage = body['stage']
            if stage not in GATES:
                return result
            decisions = self.chain(self.owner.m['decisionRefs'].get(stage), 'decision',
                                   'previousDecisionRef', stage)
            approved = {}
            for ref, d in decisions:
                if d.get('sourceClass') == 'historical' and not d.get('subjectRef'):
                    # Imported decisions have no common submission to inspect.
                    result['approvalHistory'] = 'unavailable'
                    break
                require(d.get('action') == 'approve' and d.get('operatorConfirmed') and d.get('subjectRef'))
                approved.setdefault(key(d['subjectRef']), ref)
                if d['subjectRef'] == subject:
                    result['postApproval'] = Findings(self, subject, ref).collect(detail)
                elif d['subjectRef']['revision'] < subject['revision']:
                    break
            if not approved or not body.get('previousSubjectRef'):
                return result
            for old, saved in self.chain(body['previousSubjectRef'], 'subject', 'previousSubjectRef', stage):
                decision = approved.get(key(old))
                if not decision:
                    continue
                require(body['outcomeRef'] and saved['outcomeRef'])
                if body['outcomeRef'] == saved['outcomeRef']:
                    result['priorApproval'] = Findings(self, old, decision).collect(False)
                else:
                    relation = self.earlier_basis(body['outcomeRef'], saved['outcomeRef'])
                    result['priorBasis'] = dict(state=relation, outcomeRef=saved['outcomeRef'],
                                                decisionRef=decision, subjectRef=old)
                break
        except (Incomplete, RecordUnavailable):
            result['approvalHistory'] = 'unavailable'
        return result

    def targets(self, manifest, scope, basis, condition):
        explicit = scope.get('subjectRef')
        candidates = []
        if explicit:
            body = self.resolve(explicit, 'subject', scope['stage'])
            require(body['outcomeRef'] == basis)
            return [dict(stage=body['stage'], subjectRef=explicit, action=body.get('action'))]
        for stage in GATES:
            decision = manifest['decisionRefs'].get(stage)
            adopted = self.resolve(decision, 'decision', stage)['subjectRef'] if decision else None
            require(not decision or adopted)
            proposal = manifest['subjectHeads'].get(stage)
            for ref in (adopted, proposal if proposal != adopted else None):
                if not ref:
                    continue
                body = self.resolve(ref, 'subject', stage)
                if body.get('action') == 'withdraw' or body['outcomeRef'] != basis:
                    continue
                if any(matches(c, condition) for c in body['conditions']):
                    candidates.append(dict(stage=stage, subjectRef=ref))
        return candidates


class Findings:
    def __init__(self, history, ref, decision):
        self.history = history
        self.subject = ref
        self.body = history.resolve(ref, 'subject')
        self.decision = decision
        self.conditions = {c['conditionId']: c for c in self.body['conditions']
                           if c['applicability']['state'] != 'not-applicable'}
        self.latest = {}
        self.sources = []
        self.errors = set()

    def add(self, ref, field, index, role, row, condition, **extra):
        candidates = extra.pop('candidates', [dict(stage=self.body['stage'], subjectRef=self.subject)])
        if condition['applicability']['state'] != 'applies':
            extra['uncertain'] = 'applicability'
        if len(candidates) != 1 or extra.get('uncertain'):
            bucket = 'pending'
        else:
            bucket = 'confirmed' if candidates[0]['subjectRef'] == self.subject else 'other'
        self.sources.append(dict(ref=ref, field=field, index=index, role=role,
                                 reasonPresent=bool(row.get('reason')), bucket=bucket,
                                 candidates=candidates, conditionId=condition['conditionId'], **extra))

    def evaluations(self, boundary, kind):
        h = self.history
        head = h.owner.latest(self.subject, kind)
        stop = h.approved_head(boundary, self.subject, kind)
        ref, chain, seen = head, [], set()
        while ref:
            require(key(ref) not in seen)
            seen.add(key(ref))
            body = h.resolve(ref, 'evaluation')
            require(body['subjectRef'] == self.subject and body['evaluationKind'] == kind)
            if ref == head:
                self.latest[kind] = (ref, body.get('conditionResults', []))
            if ref == stop:
                break
            chain.append((ref, body))
            ref = body['previousEvaluationRef']
        require(ref == stop)
        for ref, body in reversed(chain):
            for i, row in enumerate(body.get('conditionResults', [])):
                c = self.conditions.get(row['conditionId'])
                if c and matches(row, c) and row['result'] == 'FAIL':
                    self.add(ref, 'conditionResults', i, body['writer']['role'], row, c,
                             evaluationKind=kind)

    def work(self, manifest, ref, stop):
        chain = []
        while ref != stop:
            w = self.history.resolve(ref, 'work')
            parent = w['parentRef']
            require((not parent and ref['revision'] == 1) or
                    (parent and parent['id'] == ref['id'] and parent['revision'] == ref['revision'] - 1))
            old = self.history.resolve(parent, 'work') if parent else {}
            chain.append((ref, w, old))
            ref = parent
        for ref, w, old in reversed(chain):
            scope = w.get('scope', {})
            basis = self.body['outcomeRef']
            if scope.get('stage') not in GATES or scope.get('outcomeRef', basis) != basis:
                continue
            if not scope.get('outcomeRef') and not scope.get('subjectRef') and manifest['decisionRefs'].get('outcome') != basis:
                continue
            definitions = {c['conditionId']: c for c in w.get('conditions', [])}
            for field, answer, provenance in EVENTS:
                if all(w.get(k) == old.get(k) for k in (field, answer, provenance)):
                    continue
                for i, row in enumerate(w.get(field, [])):
                    c = self.conditions.get(row['conditionId'])
                    if not c or not matches(row, c) or row['result'] != 'FAIL':
                        continue
                    original = definitions.get(c['conditionId'])
                    role = w.get(provenance, {}).get('role')
                    try:
                        require(role and original and ds.digest(dict(original, scope=scope)) == c['conditionDigest'])
                        targets = self.history.targets(manifest, scope, basis, c)
                        uncertain = None if len(targets) == 1 else 'multiple' if targets else 'no-target'
                    except (Incomplete, RecordUnavailable):
                        self.errors.add('work-target')
                        targets, uncertain = [], 'incomplete'
                    self.add(ref, field, i, role, row, c, registeredStage=scope['stage'],
                             candidates=targets, uncertain=uncertain, specifiedRef=scope.get('subjectRef'))

    def details(self, decision):
        affected = {s['conditionId'] for s in self.sources}
        for cid in sorted(affected):
            c = self.conditions[cid]
            due = c['due']
            latest = {}
            for kind, (ref, rows) in self.latest.items():
                latest[kind] = dict(ref=ref, result=next((r['result'] for r in rows if matches(r, c)), None))
            approved = [dict(result=r['result']['result'], role=r['performer']['role'])
                        for r in decision['conditionResults'] if matches(r['result'], c)]
            yield dict(conditionId=cid, conditionDigest=c['conditionDigest'], due=due,
                       beforeDue=GATES.index(due) > GATES.index(self.body['stage']) if due in GATES else None,
                       atApproval=approved, latest=latest,
                       sources=[s for s in self.sources if s['conditionId'] == cid])

    def collect(self, detail):
        result = dict(subjectRef=self.subject, decisionRef=self.decision, state='complete')
        decision = self.history.resolve(self.decision, 'decision', self.body['stage'])
        try:
            require(self.body['outcomeRef'])
            self.history.resolve(self.body['outcomeRef'], 'decision', 'outcome')
            require(decision.get('basis') == self.body['basis'])
            boundary = self.history.boundary(self.decision)
            require(boundary['decisionRefs'].get('outcome') == self.body['outcomeRef'])
        except (Incomplete, RecordUnavailable):
            return dict(result, state='unavailable', errors=['approval-boundary'])
        if self.conditions:
            for kind in KINDS:
                try:
                    self.evaluations(boundary, kind)
                except (Incomplete, RecordUnavailable):
                    self.errors.add(kind)
            for manifest, ref, old in reversed(self.history.changes):
                if manifest['revision'] > boundary['revision']:
                    try:
                        self.work(manifest, ref, old)
                    except (Incomplete, RecordUnavailable):
                        self.errors.add('work-history')
        if self.errors:
            result.update(state='partial', errors=sorted(self.errors))
        result['counts'] = {k: sum(s['bucket'] == k for s in self.sources)
                            for k in ('confirmed', 'other', 'pending')}
        if detail:
            result['conditions'] = list(self.details(decision))
            result['evaluationRefs'] = decision['evaluationRefs']
        return result
