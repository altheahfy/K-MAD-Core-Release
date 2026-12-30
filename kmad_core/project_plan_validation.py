"""O7-only input diagnostics. Never reflect arbitrary keys or submitted values."""
import hashlib
import copy
from contextlib import contextmanager
from . import draft_store as ds

LONG_LIMIT = 200_000
STRUCTURE_LIMIT = 512 * 1024
WRITE_LIMIT = 4 * 1024 * 1024


def safe_target_relative_path(value):
    """A bounded lexical Target location, never an absolute host path or URI."""
    from pathlib import PureWindowsPath
    if type(value) is not str or not value or len(value.encode('utf-8'))>1024:return None
    if any(ord(c)<32 for c in value) or ':' in value:return None
    path=PureWindowsPath(value)
    if path.drive or path.root or '..' in path.parts:return None
    return path.as_posix()


class PlanInputError(ds.DraftError):
    def __init__(self, code, issues, *, phase='validation', path_base='arguments'):
        super().__init__(code, code + ': Input violates the documented contract; see details.')
        self.issues = issues
        self.phase = phase
        self.path_base = path_base

    def payload(self):
        value = super().payload()
        details=dict(phase=self.phase,issues=[],truncated=False,totalCount=len(self.issues),
                     primaryIssueIndex=0, validationScope='first-failure')
        if getattr(self,'validation_scope',None):details.update(validationScope=self.validation_scope,saved=False)
        for original in self.issues[:20]:
            issue = bounded_issue(original)
            candidate=dict(details,issues=details['issues']+[issue])
            if len(ds.encode(candidate))>16*1024:break
            details['issues'].append(issue)
        details['truncated']=details['issues']!=self.issues
        value['error']['details']=details
        return value


def bounded_issue(issue):
    """Owner-supplied facts only. Bound before encoding, never dump input values."""
    row = copy.deepcopy(issue)
    for key, limit in (('path',256), ('relatedPath',256), ('condition',64), ('expected',512), ('unit',64), ('blockedBy',64)):
        if type(row.get(key)) is str:
            row[key] = row[key].encode('utf-8')[:limit].decode('utf-8', errors='ignore')
    if type(row.get('recovery')) is dict:
        for key in ('operation','guide'):
            if type(row['recovery'].get(key)) is str:
                row['recovery'][key] = row['recovery'][key].encode('utf-8')[:128].decode('utf-8', errors='ignore')
    for key in ('actualCount','limit'):
        if type(row.get(key)) is int: row[key] = min(ds.MAX_INT, max(0,row[key]))
    return row


def public_details(details):
    """Bound owner diagnostics with the same closed schema used by every transport."""
    from .project_protocol import OUTPUT, validate_shape
    if type(details) is not dict:
        return None
    try:
        validate_shape(details, OUTPUT['properties']['error']['properties']['details'])
        value = copy.deepcopy(details)
        value['issues'] = []
        value['primaryIssueIndex'] = 0
        original = details['issues']
        primary = details.get('primaryIssueIndex',0)
        if not original or primary >= len(original):return None
        ordered = ([original[primary]] + original[:primary] + original[primary+1:]) if original else []
        for row in ordered:
            bounded = bounded_issue(row)
            if len(ds.encode(dict(value, issues=[*value['issues'],bounded]))) > 16*1024:
                break
            value['issues'].append(bounded)
        value['truncated'] = details['truncated'] or value['issues'] != ordered
        return value if value['issues'] else None
    except ds.DraftError:
        pass
    return None


def owner_details(code, *, actor=None):
    """Only known predicates; no guessed values or exception text."""
    conditions={
        'STALE':('expected-current','fresh expected from the same Project read','author','read-current'),
        'ROUTE_STALE':('route-current','currently selected Project identity','author','read-current'),
        'OPERATION_CONFLICT':('operation-fingerprint','same operationId with the original input only','author','read-receipt'),
        'FIXED_PLAN_REQUIRED':('fixed-plan','current formally fixed Plan','strategy','read-current'),
        'FIXED_PLAN_STALE':('fixed-plan-current','current FIX basis and authority','strategy','read-current'),
        'DESIGN_REVIEW_STALE':('request-current','evaluation bound to the current Design request','reviewer','read-current'),
        'DESIGN_BASE_STALE':('design-base','current approved Design base','author','read-current'),
        'DESIGN_APPROVAL_STALE':('design-approval','current exact Design approval','author','read-current'),
        'ROUND_BASIS_CONFLICT':('round-binding','round bound to the same approved Design','author','read-current'),
        'IMPLEMENTATION_BASIS_STALE':('implementation-basis','current Plan and approved Design binding','author','read-current'),
        'COMPLETION_IMPLEMENTATION_STALE':('completion-basis','current accepted Implementation basis','author','read-current'),
        'COMPLETION_IMPLEMENTATION_REQUIRED':('implementation-approval','accepted Implementation before Completion','author','read-current'),
        'REVIEWER_AUTH_STALE':('reviewer-qualification','active reviewer authorization','operator','read-current'),
        'INDEPENDENCE_REQUIRED':('independence','eligible non-contributing reviewer','reviewer','report-limit'),
        'EVIDENCE_STALE':('evidence-current','current evidence for the frozen subject','author','read-current'),
        'EVIDENCE_UNAVAILABLE':('evidence-available','readable fixed evidence','author','report-limit'),
        'FILE_CAS_MISMATCH':('file-current','same file version before mutation','author','read-current'),
        'TARGET_BINDING_STALE':('target-binding-current','current authorized Target binding','author','read-current'),
        'READ_SCOPE_STALE':('read-scope-current','current read scope and content digest','author','read-current'),
        'STALE_VIEW':('page-view-current','all pages from the same current viewDigest; restart at offset zero','author','read-current'),
        'BUSY':('operation-admission','wait for the existing operation to finish before retrying','author','read-current'),
        'OPERATION_LOCK_BUSY':('operation-admission','wait for the existing operation to finish before retrying','author','read-current'),
        'COMMIT_UNKNOWN':('publication-unconfirmed','read the original operation receipt before retry','author','read-receipt'),
        'PROJECT_UNAVAILABLE':('internal-cause-undetermined','read current Project; cause not determined','author','report-limit'),
        'HOST_OPERATION_FAILED':('internal-cause-undetermined','cause not determined; preserve original operation and inspect its state','author','report-limit'),
        'INVALID_INPUT':('owner-contract','input must satisfy the documented owner contract; consult the same operation schema','author','correct-input'),
        'SIZE_LIMIT':('bounded-input','published operation and payload size limits','author','correct-input'),
        'ROLE_DENIED':('role-authorized','operation allowed for the current connection role','operator','report-limit'),
        'CREDENTIAL_UNAVAILABLE':('authorization-unavailable','current connection qualification; no target information disclosed','operator','report-limit'),
        'UNAUTHENTICATED':('connection-required','authorized role connection','operator','report-limit'),
        'ROLE_CONNECTION_REQUIRED':('connection-required','authorized role connection','operator','report-limit'),
        'AUTHORIZATION_STALE':('authorization-current','fresh qualification and current Project read','operator','read-current'),
        'INVALID_ROLE_CODE':('qualification-current','valid role qualification for the selected connection','operator','report-limit'),
        'ATTRIBUTION_STALE':('attribution-current','current contribution attribution','author','read-current'),
        'ATTRIBUTION_UNCONFIRMED':('attribution-confirmed','resolved contribution history before review','author','report-limit'),
        'CONTRIBUTOR_REVIEW_DENIED':('non-contribution','independent reviewer who did not contribute to the subject','reviewer','report-limit'),
        'INDEPENDENCE_UNKNOWN':('independence-known','known contribution history and qualified independent reviewer','reviewer','report-limit'),
        'FILE_STALE':('file-cas','file bytes and digest matching the manifest or expected version','author','read-current'),
        'TARGET_ROOT_STALE':('root-identity','same bound Target root identity','author','read-current'),
        'TARGET_ROOT_UNAVAILABLE':('root-unavailable','available bound Target root; do not substitute another folder','author','report-limit'),
        'TARGET_ROOT_UNSET':('root-binding','Operator-selected Target root','operator','report-limit'),
        'TARGET_CHANGED_DURING_READ':('read-current','unchanged Target during the bounded read','author','read-current'),
        'FILE_POINTER_DENIED':('prose-pointer','permitted text replacement pointer from file-input guide','author','correct-input'),
        'FILE_PLACEHOLDER_REQUIRED':('empty-placeholder','existing empty prose string at replacement pointer','author','correct-input'),
        'FIXED_TARGET_STALE':('fixed-read-binding','exact fixedRead identity and retained target','author','read-current'),
        'FIXED_TARGET_NOT_RETAINED':('fixed-read-retained','retained fixed target; reacquire through the stage read','author','read-current'),
        'READ_SIZE_LIMIT':('bounded-read','stage-specific readPage or readView for the same request','author','read-current'),
        'SCAN_LIMIT':('bounded-scan','documented finite scan scope and limits','author','correct-input'),
        'SCAN_CONTEXT_CHANGED':('scan-current','same target binding, file identities and scope','author','read-current'),
        'SCAN_UNAVAILABLE':('scan-unavailable','scan result unavailable; cause not determined','author','report-limit'),
        'HANDOFF_TRANSITION_DENIED':('handoff-owner-transition','allowed transition by sender or assigned recipient','author','read-current'),
        'HANDOFF_BINDING_MISMATCH':('handoff-binding','same Project sharing binding','author','read-current'),
        'DESIGN_EVIDENCE_STAGE_REQUIRED':('evidence-stage','current support/critical evidence at design-decision; future-only obligations from fixed structure','reviewer','correct-input'),
        'UNSUPPORTED_DEPENDENCY_CONTRACT':('contract-version','dependencyContractVersion 3; reacquire the Design request','author','read-current'),
        'VERIFICATION_CONTRACT_UPGRADE_REQUIRED':('contract-version','Plan v5, Design dependencyContractVersion 4, evaluation verificationVersion 2; preserve history and amend through normal stages','author','read-current'),
        'VERIFICATION_INCOMPLETE':('due-verification','resolve the due test results and evidence reported by the stage reader','reviewer','read-current'),
        'IMPLEMENTATION_DESIGN_OBLIGATION_REQUIRED':('approved-design-obligation','all approved Implementation obligation IDs with required verified evidence','reviewer','read-current'),
        'COMPLETION_DESIGN_OBLIGATION_INVALID':('approved-design-obligation','exact Completion obligation ID and approved Design evaluation ref','reviewer','read-current'),
    }
    groups=[
        (('PROPOSAL_STALE','CELL_STALE','SOURCE_STALE','REVIEW_STALE','NATIVE_PREVIEW_STALE','SESSION_STALE'),
         ('version-current','fresh exact subject/version from the same operation read','author','read-current')),
        (('AUTH_STALE','CREDENTIAL_STALE','CREDENTIAL_REVOKED','CREDENTIAL_REVOKED_OR_ROLE_CHANGED','REVIEWER_AUTH_STALE'),
         ('qualification-current','active role qualification; no subject details disclosed','operator','report-limit')),
        (('AUTHORITY_STALE','BASIS_STALE','PLAN_BASIS_STALE','OUTCOME_NOT_CURRENT','COMPLETION_SUBJECT_STALE'),
         ('authority-basis-current','current Outcome and exact formally adopted basis','strategy','read-current')),
        (('IMPLEMENTATION_REVIEW_STALE','COMPLETION_REVIEW_STALE','RULE_SET_MISMATCH','RULE_CONTRACT_STALE'),
         ('review-basis-current','evaluation for the same current request and Rule Set','reviewer','read-current')),
        (('IMPLEMENTATION_EVIDENCE_REQUIRED','IMPLEMENTATION_EVIDENCE_UNVERIFIED','COMPLETION_EVIDENCE_REQUIRED','COMPLETION_EVIDENCE_UNVERIFIED','UPSTREAM_VERSION_UNVERIFIED'),
         ('required-evidence','available independent observations of the required subject and version; report unverified limits truthfully','reviewer','report-limit')),
        (('IMPLEMENTATION_REFERENCE_INVALID','COMPLETION_REFERENCE_INVALID','UNKNOWN_REFERENCE','UNKNOWN_IMPLEMENTATION_REFERENCE','UNKNOWN_COMPLETION_REFERENCE','INVALID_OBSERVATION_REF'),
         ('reference-membership','exact reference returned by this Project and stage','author','read-current')),
        (('A_CHECK_REQUIRED','PLAN_REVIEW_REQUIRED','INDEPENDENT_PLAN_REQUIRED','IMPLEMENTATION_REVIEW_REQUIRED','COMPLETION_REVIEW_REQUIRED'),
         ('stage-review-required','required stage evaluation and its findings before native decision','reviewer','read-current')),
        (('HISTORY_UNAVAILABLE','COMPLETION_HISTORY_UNAVAILABLE','CANONICAL_DATA_MISSING','REVISION_INPUT_UNAVAILABLE'),
         ('record-unavailable','required original record unavailable; do not replace it with an inferred result','author','report-limit')),
    ]
    for codes,condition in groups:
        for key in codes:conditions.setdefault(key,condition)
    if code not in conditions:return None
    condition,expected,next_actor,recovery=conditions[code]
    if code in ('STALE','ROUTE_STALE','STALE_VIEW','BUSY','OPERATION_LOCK_BUSY','OPERATION_CONFLICT','INVALID_INPUT','SIZE_LIMIT','COMMIT_UNKNOWN','PROJECT_UNAVAILABLE','HOST_OPERATION_FAILED'):
        next_actor=actor or next_actor
    path=('/remote/page/viewDigest' if code=='STALE_VIEW' else '/expected' if code in ('STALE','ROUTE_STALE') else '/operationId' if code=='OPERATION_CONFLICT' else
          '/auth' if next_actor=='operator' and ('AUTH' in code or 'CREDENTIAL' in code or 'ROLE' in code or code=='UNAUTHENTICATED') else '/')
    return dict(phase='publication' if code=='COMMIT_UNKNOWN' else 'internal' if code in ('PROJECT_UNAVAILABLE','HOST_OPERATION_FAILED') else 'precondition',
                issues=[dict(path=path,condition=condition,expected=expected,nextActor=next_actor,
                    recovery=dict(kind=recovery,operation='read',guide='recovery/unknown' if recovery=='read-receipt' else 'recovery/invalid-input'))],
                primaryIssueIndex=0,truncated=False,totalCount=1,validationScope='first-failure')


def require(ok, path, condition, expected, code='INVALID_INPUT', **safe_counts):
    if not ok:
        raise PlanInputError(code, [dict(path=path, condition=condition,
                                        expected=expected, **safe_counts)])


def gate(ok, path, condition, expected, code, actor, *, operation='read',
         recovery='read-current', path_base='evaluation-response', **counts):
    """Semantic owner predicate. Caller supplies meaning, path and next actor."""
    if not ok:
        raise PlanInputError(code, [dict(path=path,condition=condition,expected=expected,nextActor=actor,
            recovery=dict(kind=recovery,operation=operation,guide='recovery/unknown' if recovery in ('read-receipt','report-limit') else 'recovery/invalid-input'),**counts)],
            phase='precondition',path_base=path_base)


def diagnosed(path, condition, expected, actor, *, path_base='evaluation-response'):
    """Annotate a specific owner sub-contract; retain more precise inner issues.

    No input/exception text is inspected or echoed, and no predicate is retried.
    The owner chooses this field and meaning at its function declaration.
    """
    from functools import wraps
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args,**kwargs):
            try:return fn(*args,**kwargs)
            except PlanInputError:raise
            except ds.DraftError as exc:
                if hasattr(exc,'path_base'):raise
                next_actor='operator' if exc.code in ('REVIEWER_AUTH_STALE','AUTHORIZATION_STALE','CREDENTIAL_REVOKED') else actor
                gate(False,path,condition,expected,exc.code,next_actor,path_base=path_base)
        return wrapped
    return decorate


@contextmanager
def diagnostic_field(path, condition, expected, actor, *, path_base='arguments'):
    """Index-aware owner boundary around one already selected contract row."""
    try:yield
    except PlanInputError:raise
    except ds.DraftError as exc:
        if hasattr(exc,'path_base'):raise
        next_actor='author' if exc.code in ('EVIDENCE_STALE','EVIDENCE_UNAVAILABLE') else actor
        gate(False,path,condition,expected,exc.code,next_actor,path_base=path_base)


def problem(value, exc, stage, *, prefix='problem'):
    """Project an owner's caught denial without changing its code or verdict."""
    details = public_details(exc.payload()['error'].get('details')) if isinstance(exc,ds.DraftError) else None
    if details is None:
        details = owner_details(getattr(exc,'code','EVIDENCE_UNAVAILABLE'))
    if details is None:
        details = dict(phase='internal',issues=[dict(path='/',condition='cause-undetermined',expected='Cause not determined; read current stage and report the limit.',nextActor='author',
            recovery=dict(kind='report-limit',operation=stage+'_read',guide='recovery/unknown'))],truncated=False,totalCount=1,primaryIssueIndex=0,validationScope='first-failure')
    details = copy.deepcopy(details)
    base = getattr(exc,'path_base','state')
    if base == 'arguments':
        base = 'evaluation-response'
        for row in details['issues']:
            if row['path'].startswith('/payload/'):
                row['path'] = row['path'][8:]
    for row in details['issues']:
        row.setdefault('nextActor','reviewer')
        row.setdefault('recovery',dict(kind='read-current',operation=stage+'_review_request',guide='recovery/invalid-input'))
        if row['recovery']['operation']=='read':row['recovery']['operation']=stage+'_read'
    details.pop('saved',None)
    value[prefix+'Details'] = details
    value[prefix+'Context'] = dict(code=getattr(exc,'code','EVIDENCE_UNAVAILABLE'),pathBase=base)
    subject = {k:value[k] for k in ('requestDigest','evaluationRef') if value.get(k)}
    if subject:value[prefix+'Context']['subject']=subject
    if prefix=='problem':
        row=details['issues'][0]
        value['nextAction']=row['nextActor']+': '+row['condition']+'; '+row['recovery']['operation']
    return details


def exact(value, fields, path, optional=()):
    require(type(value) is dict, path, 'type', 'object')
    require(set(fields) <= set(value) <= set(fields) | set(optional), path,
            'fields', 'documented required and optional fields only')


def text(value, path, limit=4000):
    prose={'reason','hypothesis','claim','limitations','limits','selectionReason','nonContribution',
           'counterexamples','unknowns','necessity','alternative','transformation','sourceRef','conclusion'}
    if limit==4000 and path.rsplit('/',1)[-1] in prose:limit=1024*1024
    require(type(value) is str, path, 'type', 'nonblank UTF-8 text')
    require(len(value) <= limit, path, 'maxLength', 'bounded text',
            actualCount=len(value), limit=limit, unit='codePoints')
    require(bool(value.strip()), path, 'nonblank', 'nonblank text')
    try:
        encoded=value.encode('utf-8')
        if limit==1024*1024:require(len(encoded)<=limit,path,'encodedSize','UTF-8 text at most 1 MiB','SIZE_LIMIT')
    except UnicodeError:
        require(False, path, 'unicode', 'valid UTF-8')


def reference(ref, path, validate_ref, kind=None):
    try:
        validate_ref(ref)
    except (ds.DraftError, TypeError, KeyError):
        require(False, path, 'referenceShape', 'kind/id/revision/digest')
    if kind:
        require(ref['kind'] == kind, path + '/kind', 'referenceKind', kind)


def validate(payload, validate_ref, records=None):
    require(type(payload) is dict, "/payload", "type", "object")
    require(type(payload.get("structure")) is dict, "/payload/structure", "type", "object")
    require(payload['structure'].get('contractVersion')==5,'/payload/structure/contractVersion','version','5','VERIFICATION_CONTRACT_UPGRADE_REQUIRED')
    from .project_plan_structure import validate
    return validate(payload, validate_ref, records)["coverage"]
