"""One public contract for Project work, submissions and judgments (Design R3)."""
from .draft_protocol import obj, UUID, nullable
from .project_source_scan import input_schema as scan_input_schema

STAGES = ('matrix-revision', 'assessment', 'outcome', 'plan', 'design',
          'implementation', 'completion', 'feedback')
REQUIRED_DOCUMENTS={'plan':('plan','ac','testPlan'),'design':('design',),'implementation':('actual',),
    'completion':('completion',),'matrix-revision':('matrix',),'assessment':('assessment',),
    'outcome':('outcome',),'feedback':('feedback',)}
KINDS = ('work', 'material', 'subject', 'evaluation', 'decision', 'message',
         'history', 'matrix', 'assessment', 'outcome')
VERDICTS = ('PASS', 'FAIL', 'REVIEW_REQUIRED', 'UNKNOWN', 'NOT_RUN')
WRITES = frozenset(('work_save', 'material_save', 'submission_save', 'evaluation_save',
                    'message_send', 'project_upgrade', 'plan_source_scan'))
READS = frozenset(('work_read', 'submission_read', 'evaluation_read', 'history_read',
                   'history_diff', 'message_read', 'operation_read', 'project_upgrade_read'))
OPERATIONS = WRITES | READS
TEXT = dict(type='string', minLength=1, maxLength=1024*1024)
HASH = dict(type='string', pattern='^[0-9a-f]{64}$')
REF = obj(dict(kind=dict(enum=list(KINDS)), id=TEXT,
               revision=dict(type='integer', minimum=0), digest=HASH))
CONTENT = dict(oneOf=[obj(dict(text=TEXT)), obj(dict(ref=REF, selector=TEXT), ['ref'])])


def array(item): return dict(type='array', items=item, maxItems=4096)
def fields(properties, required=()): return obj(properties, list(required))


CONDITION = fields(dict(conditionId=TEXT, requirement=CONTENT,
    applicability=fields(dict(state=dict(enum=['applies','not-applicable','unknown']),
                              reason=CONTENT, sourceRef=REF), ['state']),
    due=dict(enum=[*STAGES,'unknown']), assessor=TEXT,
    evidenceMode=dict(enum=['recorded-result','observed-result','operator-use']), sourceRef=REF),
    ['requirement','applicability','due','assessor'])
RESULT = fields(dict(conditionId=TEXT, conditionDigest=HASH, result=dict(enum=list(VERDICTS)),
    reason=CONTENT, evidenceRefs=dict(array(REF),description='Result grounds. Target leaves/wrappers are live-checked; containers are saved records. observed-result needs an available live host Target leaf, not record-only.')), ['conditionId','conditionDigest','result'])
WORK_FIELDS = dict(content=CONTENT, title=TEXT, assignee=nullable(TEXT), confirmer=nullable(TEXT),
    scope=fields(dict(stage=dict(enum=list(STAGES)), subjectRef=REF, outcomeRef=REF)),
    due=TEXT, conditions=array(CONDITION), relatedRefs=array(REF), sourceKey=TEXT)
WORK = dict(oneOf=[fields(WORK_FIELDS, ['content']), fields(dict(workRef=REF,
    expectedWorkRevision=dict(type='integer',minimum=0,description='Omit to use workRef.revision, never current head automatically. Explicit value must equal the supplied current workRef revision.'),
    action=dict(enum=['edit','accept','report','confirm','block','resume','withdraw','reopen','assign']),
    changes=fields(WORK_FIELDS), reason=CONTENT, relatedRefs=array(REF)),
    ['workRef','action'])])
MATERIAL = dict(oneOf=[obj(dict(content=CONTENT)), fields(dict(target=TEXT,
    contentSha256=HASH), ['target','contentSha256'])])
RULE = fields(dict(ruleId=TEXT, verdict=dict(enum=list(VERDICTS)), reason=CONTENT,
                   observationRefs=array(REF)), ['ruleId','verdict','reason'])
CONDITION_REVIEW = fields(dict(conditionsDigest=HASH, verdict=dict(enum=list(VERDICTS)),
                               reason=CONTENT), ['conditionsDigest','verdict'])
REASSESSMENT = fields(dict(subjectRef=REF, result=dict(enum=list(VERDICTS)),
                            evidenceRefs=array(REF), ruleIds=array(TEXT), reason=CONTENT))
IMPACT = fields(dict(affectedRefs=array(REF), priorEvidenceRefs=array(REF),
                     reassessment=REASSESSMENT))
CHANGE_IMPACT = fields(dict(state=dict(enum=['no-comparison','no-impact','impact','unknown']),
                            scope=CONTENT, reason=CONTENT, comparisonRefs=array(REF),
                            impacts=array(IMPACT)), ['state'])
PAYLOADS = {
    'plan_source_scan': scan_input_schema(),
    'work_save': dict(oneOf=[WORK, obj(dict(batch=array(WORK)))]),
    'material_save': MATERIAL,
    'submission_save': fields(dict(stage=dict(enum=list(STAGES)), documents=dict(type='object',
        additionalProperties=CONTENT), planAgreementRef=REF, reflection=CONTENT,
        adoptedMaterials=array(REF), workChanges=array(WORK),
        materials=array(MATERIAL), roundId=nullable(TEXT)), ['stage','documents']),
    'evaluation_save': fields(dict(subjectRef=REF,
        evaluationKind=dict(enum=['a-check','strategy-feedback','independent-review','b-check']),
        planAgreement=fields(dict(action=dict(enum=['record','withdraw'])), ['action']),
        planAgreementBindingRef=REF,
        judgment=CONTENT, verdict=dict(enum=list(VERDICTS)), ruleResults=array(RULE),
        observationRefs=dict(array(REF),description='Host acquisitions by this reviewer: common-record-read proves the saved record was read, not current Target execution. Existing relevance and provenance checks apply.'),
        evidenceRefs=dict(array(REF),description='Grounds of this judgment, including history. Target leaves/transparent material wrappers are checked live. subject/evaluation/decision/work/matrix/assessment/outcome/message/history are record-only; their contents are not recursively live evidence.'), conditionResults=array(RESULT),
        nonContribution=dict(CONTENT, description='Explain involvement across chats/PCs as text or existing report ref/selector. Review suggestions alone do not impair independence; authoring the subject or substantively devising/deciding its design does. Such contribution requires non-PASS and another R; uncertainty requires non-PASS. Not machine proof.'), reviewScope=CONTENT, limits=CONTENT,
        conditionDefinitionReview=CONDITION_REVIEW,
        changeImpact=CHANGE_IMPACT,
        technical=dict(enum=list(VERDICTS)), priorDisposition=obj(dict(evaluationRef=REF,explanation=CONTENT))),
        ['subjectRef','evaluationKind','judgment']),
    'message_send': fields(dict(content=CONTENT,to=TEXT,relatedRefs=array(REF),replyTo=REF), ['content']),
    'project_upgrade': fields(dict(classifications=array(obj(dict(sourceKey=TEXT,
        classification=dict(enum=['work','message','unknown'])))))),
}


PAYLOADS['submission_save'] = dict(oneOf=[
    PAYLOADS['submission_save'],
    obj(dict(action=dict(const='withdraw'), subjectRef=REF, reason=CONTENT)),
    obj(dict(action=dict(const='bind-plan-agreement'), subjectRef=REF, planAgreementRef=REF, reflection=CONTENT)),
])
HISTORY_FILTER = fields(dict(kind=dict(enum=list(KINDS)), id=TEXT, stage=dict(enum=list(STAGES)), roundId=TEXT, outcomeRef=REF))


def describe(schema, descriptions):
    for key,text in descriptions.items():
        field=schema['properties'][key]
        schema['properties'][key]=dict(field,description=text+((' '+field['description']) if field.get('description') else ''))


describe(REF,dict(kind='Kind from Core read.',id='Exact id from read/save.',revision='Returned revision, never auto-latest.',digest='Returned SHA-256; never recompute edited content.'))
CONTENT['description']='Use text OR saved ref with optional selector. Text is prose unless documents requires JSON; refs avoid duplicate transcription.'
describe(CONTENT['oneOf'][0],dict(text='Prose or required document JSON, stored as UTF-8.'))
describe(CONTENT['oneOf'][1],dict(ref='Ref from material/history read.',selector='Optional content JSON pointer; omit=whole.'))
describe(CONDITION,dict(conditionId='Stable id; omitted on creation=Core assigns. Report returned id.',requirement='S/A requirement and source; Core does not judge sufficiency.',applicability='Applicability judgment; give reason/source when needed.',due='Result due stage or unknown; future is not satisfied.',assessor='Assessor role/participant or operator from work assignment.',evidenceMode='Default recorded-result=saved result; observed-result=live host Target; operator-use=human use. Read is not execution.',sourceRef='Optional existing source record.'))
describe(CONDITION['properties']['applicability'],dict(state='Caller judges applicability.',reason='Explain why this state applies; unknown is not an exemption.',sourceRef='Existing source for this applicability judgment.'))
describe(RESULT,dict(conditionId='Copy from subject/work conditions.',conditionDigest='Copy the matching current condition digest from the subject read.',result='Assessor result; negative/unknown/not-run are valid, not an automatic PASS.',reason='Explain result with available grounds; operator-use remains human-owned.'))
for branch in WORK['oneOf']:
    descriptions=dict(content='Task statement defined by S/A; required to create a work item.',title='Optional short task label.',assignee='Participant/role assignment, or null for unassigned.',confirmer='Participant/role that confirms the result, or null.',scope='Optional stage/subject/Outcome references; copy existing refs.',due='Optional task deadline description; condition due is separately stage-based.',conditions='Optional task-specific requirements; no invented conditions or automatic satisfaction.',relatedRefs='Optional existing related records.',sourceKey='Optional stable source identifier; duplicate creation is rejected. Update its existing workRef instead.',workRef='Current work head from work_read; stale head is rejected.',action='edit/withdraw: creator; assign: creator or S; accept/report: assignee; block/resume: creator or assignee; confirm: confirmer (default creator); reopen: creator or confirmer. Accept: pending; report: accepted/blocked/reported; confirm: reported; resume: blocked with known previous pending/accepted/reported state (restore it); reopen: reported/confirmed.',changes='edit: changed fields; assign: only assignee, plus reason. No changes for other actions.',reason='Report/block/withdraw/reopen/assign require reasons; resume does not. report/confirm may carry JSON text {conditionResults:[{conditionId,conditionDigest,result,reason?,evidenceRefs?}]}; omit confirm reason to record an empty result, not a fabricated PASS.')
    describe(branch,{k:v for k,v in descriptions.items() if k in branch['properties']})
describe(PAYLOADS['submission_save']['oneOf'][0],dict(stage='Submission stage; author role depends on stage, independent reviewer never authors its own subject.',documents='Required document names: '+'; '.join(k+'='+','.join(v) for k,v in REQUIRED_DOCUMENTS.items())+'. Extra documents remain allowed. Plan/AC/testPlan/design/actual/completion are free prose; Matrix/Assessment/Outcome/Feedback use the owner JSON definitions.',adoptedMaterials='Optional preserved record refs included in the proposal basis; not automatic live evidence.',workChanges='Optional work updates in the same submission transaction; workRef must still be current.',materials='Optional materials published in the same transaction.',roundId='Implementation/Completion: current round from approved Design read. Do not invent. Other stages may omit/null.'))
describe(PAYLOADS['submission_save']['oneOf'][1],dict(action='Withdraw only the unadopted current subject by its permitted stage author.',subjectRef='Exact current submission ref to withdraw.',reason='Reason for withdrawal.'))
describe(PAYLOADS['submission_save']['oneOf'][0],dict(
    planAgreementRef='Plan only, with reflection: latest S agreement on the discussed original. Bind when submitting its direct revision.',
    reflection='Author account of how Plan, AC and testPlan reflect the discussion.'))
describe(PAYLOADS['submission_save']['oneOf'][2],dict(
    action='Bind the agreement to an existing Plan without editing the submission.',
    subjectRef='Current unfixed Plan ref.',planAgreementRef='Latest S agreement ref for this exact Plan.',
    reflection='Author account of how the agreed structure is already reflected.'))
describe(PAYLOADS['evaluation_save'],dict(
    planAgreement='Strategy feedback on an exact Plan: record the Operator discussion or withdraw the current result.',
    planAgreementBindingRef='Required for Plan A-check and independent review PASS. Copy planAgreement.bindingRef.'))
describe(PAYLOADS['evaluation_save'],dict(subjectRef='Exact subjectRef from submission_read.',evaluationKind='a-check/b-check: author; strategy-feedback: strategy; independent-review: eligible non-contributing reviewer. Read current subject requirements.',judgment='Your substantive assessment with grounds; required even for negative/unknown results.',verdict='Omitted means UNKNOWN. PASS alone does not confer clearance.',ruleResults='Independent review: assess the subject read ruleSet, all five original Rules. Never copy constant PASS.',conditionResults='Results due now, by their designated assessor. Copy ids/digests from subject read; future results are not assumed.',reviewScope='Independent reviewer: describe actually examined scope.',limits='Independent reviewer: describe limitations, including uncertainty.',conditionDefinitionReview='P/D/I/C independent review: judge completeness/consistency of requirements, including a reason when conditions are empty. Copy conditionsDigest from subject read.',technical='Design/Implementation independent review: technical verdict; does not replace Rule or condition judgments.',priorDisposition='When requiredPriorEvaluationRef is present on subject read: address that exact evaluation and its findings.'))
describe(CONDITION_REVIEW,dict(conditionsDigest='Copy subject read conditionsDigest, even for zero conditions.',verdict='Reviewer judges requirement sufficiency, not future execution.',reason='Explain sufficiency or omissions; zero conditions still needs an explanation.'))
describe(PAYLOADS['evaluation_save'],dict(changeImpact='One answer by the independent reviewer for Plan, Design, Implementation or Completion. Omission can be saved; new Operator approval requires an eligible answer. Read the current submission for required comparison refs.'))
describe(CHANGE_IMPACT,dict(scope='Search and comparison scope.',reason='Reason for the impact judgment or what remains unknown.',comparisonRefs='Exact versions compared, including the required comparison refs from the current submission.',impacts='For impact, list each affected prior result or decision and its reassessment.'))
describe(REASSESSMENT,dict(subjectRef='Exact subjectRef of this same evaluation.',evidenceRefs='Evidence for the reassessment on this version. Existing Rule observations can be reused via ruleIds.',ruleIds='Passing Rule results in this same evaluation; reuse their reasons and observations.',reason='Reassessment grounds when no Rule result carries them.'))
describe(RULE,dict(ruleId='Exact id from subject read ruleSet.',verdict='Independent Rule judgment; unknown/negative remain valid.',reason='Evidence, counterexamples and limits for this Rule.',observationRefs='Existing host acquisitions relevant to this judgment.'))
describe(MATERIAL['oneOf'][0],dict(content='Content text or saved ref/selector; preserved record container.'))
describe(MATERIAL['oneOf'][1],dict(target='Target-relative file path in the authorized target; reference only, not an execution claim.',contentSha256='SHA-256 from Target read for these bytes; a changed live leaf cannot satisfy evidence checks.'))
describe(PAYLOADS['message_send'],dict(content='Ordinary coordination text or report reference, not a work registration.',to='Optional recipient; omitted is shared project communication.',relatedRefs='Optional records discussed by this message.',replyTo='Optional exact prior message ref.'))
describe(PAYLOADS['project_upgrade'],dict(classifications='Historical migration classification only; sourceKey comes from project_upgrade_read, classification work/message/unknown. This does not authorize a migration outside approved scope.'))


def share_definitions(value):
    """Share known owner types within one declaration, not generic deduplication."""
    import copy
    known={'RecordRef':REF,'Content':CONTENT,'Condition':CONDITION,'ConditionResult':RESULT,'WorkFields':fields(WORK_FIELDS),
           'Work':WORK,'Material':MATERIAL,'RuleResult':RULE,'ConditionReview':CONDITION_REVIEW}
    definitions={}
    def walk(node,skip=None):
        if isinstance(node,list):return [walk(v,skip) for v in node]
        if not isinstance(node,dict):return node
        for name,source in known.items():
            if name=='WorkFields' and name!=skip and node.get('properties')==WORK_FIELDS and node.get('additionalProperties') is False:
                if name not in definitions:definitions[name]=walk(source,name)
                return dict({'$ref':'#/$defs/'+name},required=node.get('required',[]),**({'description':node['description']} if 'description' in node else {}))
            if name!=skip and {k:v for k,v in node.items() if k!='description'}=={k:v for k,v in source.items() if k!='description'}:
                if name not in definitions:definitions[name]=walk(source,name)
                return dict({'$ref':'#/$defs/'+name},**({'description':node['description']} if node.get('description')!=source.get('description') and 'description' in node else {}))
        return {k:walk(v,skip) for k,v in node.items()}
    result=walk(copy.deepcopy(value))
    if definitions:result.setdefault('$defs',{}).update(definitions)
    return result


def inputs(session):
    expected = obj(dict(session=session, manifestRef=nullable(obj(dict(format=dict(enum=[1,2,3]),digest=HASH)))))
    result = {op: obj(dict(contractVersion=dict(const=1,description='Input version 1; response readContract=2 is not an input.'), operationId=UUID,
                           expected=expected, payload=PAYLOADS[op])) for op in WRITES}
    for op in READS:
        props = dict(expected=session)
        if op in ('work_read','submission_read','evaluation_read','message_read','history_read'):
            props.update(ref=REF, id=TEXT, stage=dict(enum=list(STAGES)),
                         cursor=obj(dict(offset=dict(type='integer',minimum=0),manifestDigest=nullable(HASH))),
                         limit=dict(type='integer',minimum=1,maximum=100),
                         readPage=fields(dict(offset=dict(type='integer',minimum=0),contentDigest=HASH)))
        if op == 'history_read':
            props['filter']=HISTORY_FILTER
            props['cursor']=obj(dict(offset=dict(type='integer',minimum=0),manifestDigest=nullable(HASH),filterDigest=HASH), ['offset','manifestDigest'])
        if op == 'history_diff': props.update(before=REF,after=REF,readPage=fields(dict(offset=dict(type='integer',minimum=0),contentDigest=HASH)))
        if op == 'operation_read': props['operationId'] = UUID
        result[op] = fields(props, ['expected',*(['before','after'] if op=='history_diff' else
                                                ['operationId'] if op=='operation_read' else [])])
    for op,s in result.items():
        s['properties']['expected']=dict(s['properties']['expected'],description=('Copy work_read.workData.expected (session+manifestRef).' if op in WRITES else 'Copy list.expected. Writes instead use workData.expected.'))
        if op in WRITES:
            s['properties']['operationId']=dict(s['properties']['operationId'],description='Caller UUID; uncertain effect: operation_read, same id/raw input. New input/id only after not-executed.')
        else:
            describe(s,{k:v for k,v in dict(ref='Exact saved record ref; retain digest/revision.',id='Optional record id to filter current heads.',stage='Optional stage filter.',cursor='Copy nextCursor unchanged, including on empty pages.',limit='Items per page, 1..100; default 20.',readPage='Optional UTF-8 byte paging. Follow nextOffset and contentDigest from the first page.',filter='History kind/id/stage/roundId/outcomeRef filters; do not combine conflicting aliases.',before='Exact earlier saved record.',after='Exact later saved record.',operationId='Original caller operation UUID to read its receipt; never retry unknown effects under a new id.').items() if k in s['properties']})
    return result


def validate_evaluation_fields(payload):
    """Explain the retired input without reflecting its submitted value."""
    from .project_plan_validation import require
    if isinstance(payload,dict):
        require('crossInstallationDeclaration' not in payload,
                '/payload/crossInstallationDeclaration','retired-field',
                'This field is retired for new evaluations. Follow the public independence guide and explain your own involvement once in existing nonContribution; removing this field does not establish PASS.')


def validate(op, args, session):
    from .project_protocol import validate_shape
    from .project_plan_validation import require
    from . import draft_store as ds
    require(len(ds.encode(args)) <= 2*1024*1024, '/', 'encodedSize', 'at most 2 MiB', 'SIZE_LIMIT')
    if op=='evaluation_save':validate_evaluation_fields(args.get('payload'))
    if 'fixedRead' in args:
        from .project_protocol import public_input
        validate_shape(args,public_input(op))
    else:validate_shape(args, inputs(session)[op])


def allowed(role, op):
    return role in ('strategy','author','reviewer') and (op != 'project_upgrade' or role == 'author') and (op != 'plan_source_scan' or role in ('author','reviewer'))
