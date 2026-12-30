"""Session-mode contracts, separate from the unchanged B contracts."""
from . import draft_store as ds
from .draft_protocol import obj, UUID, NUM, CONTENT, OUTPUT, nullable, S

EXPECTED = obj(dict(sessionId=UUID, routingEpoch=NUM, documentId=UUID,
                    documentRevision=NUM, workspaceId=UUID, workspaceRevision=NUM,
                    selectionEpoch=NUM, projectId=UUID, projectRevision=NUM))
INPUTS = {
    'list': obj({}),
    'read': obj(dict(expected=EXPECTED, snapshot=dict(enum=['working', 'saved']))),
    'propose': obj(dict(expected=EXPECTED, content=CONTENT)),
    'update': obj(dict(expected=EXPECTED, content=CONTENT)),
    'save': obj(dict(expected=EXPECTED)),
    'cognition': obj(dict(expected=EXPECTED)),
}
from .project_target_files import schemas as file_schemas
INPUTS.update(file_schemas())
from .project_handoff_schema import inputs as handoff_inputs
INPUTS.update(handoff_inputs(EXPECTED))
REVISION_EXPECTED = obj(dict(session=EXPECTED, base=dict(type='object'), proposal=nullable(dict(type='object')), controlRevision=dict(type='integer',minimum=0)))
INPUTS.update({
    'revision_read': obj(dict(expected=EXPECTED,proposalId=nullable(UUID))),
    'revision_save': obj(dict(expected=REVISION_EXPECTED,operationId=UUID,content=CONTENT,mappingIntent=dict(type='array'),contributor=S,lineage=dict(type='object'))),
    'revision_review': obj(dict(expected=REVISION_EXPECTED,operationId=UUID,response=dict(type='object'))),
    'revision_withdraw': obj(dict(expected=REVISION_EXPECTED,operationId=UUID,reason=S)),
    'revision_history': obj(dict(expected=EXPECTED,cursor=nullable(dict(type='object')),limit=dict(type='integer',minimum=1,maximum=20))),
    'revision_resolve': obj(dict(expected=EXPECTED,reference=dict(type='object'))),
})
DECISION_EXPECTED = obj(dict(session=EXPECTED,base=dict(type='object'),proposal=nullable(dict(type='object')),controlRevision=dict(type='integer',minimum=0)))
DECISION_WRITES = tuple(k+'_'+a for k in ('assessment','outcome') for a in ('save','withdraw'))
for kind in ('assessment','outcome'):
    INPUTS[kind+'_read']=obj(dict(expected=EXPECTED,proposalRef=nullable(dict(type='object')),cursor=nullable(dict(type='object'))), ['expected'])
    INPUTS[kind+'_save']=obj(dict(expected=DECISION_EXPECTED,operationId=UUID,previousRef=nullable(dict(type='object')),contentInput=dict(type='object'),declaredAuthor=S))
    INPUTS[kind+'_withdraw']=obj(dict(expected=DECISION_EXPECTED,operationId=UUID,proposalRef=dict(type='object'),reason=S))
REVISION_WRITES = ('revision_save','revision_review','revision_withdraw')
from .project_participants import PLAN_WRITES as ROLE_PLAN_WRITES
from .project_participants import DESIGN_WRITES as ROLE_DESIGN_WRITES
DESIGN_WRITES = frozenset().union(*ROLE_DESIGN_WRITES.values())
from .project_participants import IMPLEMENTATION_WRITES as ROLE_IMPLEMENTATION_WRITES
IMPLEMENTATION_WRITES = frozenset().union(*ROLE_IMPLEMENTATION_WRITES.values())
from .project_participants import COMPLETION_WRITES as ROLE_COMPLETION_WRITES
COMPLETION_WRITES = frozenset().union(*ROLE_COMPLETION_WRITES.values())
PLAN_WRITES = frozenset().union(*ROLE_PLAN_WRITES.values())
PLAN_EXPECTED = obj(dict(session=EXPECTED, controlRevision=dict(type='integer', minimum=0),
                        proposalRef=nullable(dict(type='object')), outcomeRef=nullable(dict(type='object')),
                        authorizationRevision=nullable(NUM)))
INPUTS['plan_delta_preview'] = obj(dict(expected=PLAN_EXPECTED, payload=dict(type='object')))
for operation in PLAN_WRITES:
    INPUTS[operation] = obj(dict(expected=PLAN_EXPECTED, operationId=UUID, payload=dict(type='object',description='Plan save/import requires explicit structure.contractVersion=5 (review v7). Review uses a common report and all five Rule judgments. See execution guide.')))
# Advertise the same closed vocabulary used by the pure reconstructor.
from . import project_plan_delta as delta
_delta_hash = dict(type='string', pattern='^[0-9a-f]{64}$')
_delta_ref = obj(dict(kind=S, id=UUID, revision=NUM, digest=_delta_hash))
_delta_fields = dict(old=dict(type='string',minLength=1), new=dict(type='string'), field=dict(enum=['plan','acceptanceCriteria','testPlan']),
                     collection=dict(enum=list(delta.NODES)),
                     value=dict(type='object'), beforeDigest=_delta_hash,
                     afterId=nullable(S), afterRef=nullable(_delta_ref), ref=_delta_ref)
_delta_ops = [obj({'op': {'const': kind}, **{key: _delta_fields.get(key,S) for key in fields.split()}})
              for kind, fields in delta.SHAPES.items()]
for operation in (delta.PREVIEW, delta.SAVE):
    fields=dict(version=dict(const=2), baseRef=_delta_ref, basePayloadDigest=_delta_hash,
                ops=dict(type='array',minItems=1,maxItems=32,items=dict(oneOf=_delta_ops)))
    if operation == delta.SAVE:
        fields['resultPayloadDigest'] = _delta_hash
    INPUTS[operation]['properties']['payload'] = obj(fields)
for operation in ('plan_read', 'plan_review_request'):
    INPUTS[operation] = obj(dict(expected=EXPECTED))
INPUTS['plan_history'] = obj(dict(expected=EXPECTED, cursor=nullable(dict(type='integer',minimum=0))))
INPUTS['plan_resolve'] = obj(dict(expected=EXPECTED, reference=dict(type='object')))
READ_PAGE = obj(dict(offset=dict(type='integer',minimum=0), contentDigest=S, field=dict(enum=['plan','acceptanceCriteria','testPlan'])), ['offset'])
for operation in ('plan_resolve','plan_review_request'):
    INPUTS[operation]['properties']['readPage'] = READ_PAGE

for operation in DESIGN_WRITES:
    INPUTS[operation] = obj(dict(expected=PLAN_EXPECTED, operationId=UUID, payload=dict(type='object')))
for suffix in ('read', 'review_request', 'history', 'resolve'):
    INPUTS['design_' + suffix] = INPUTS['plan_' + suffix]

INPUTS['plan_resolve'] = {**INPUTS['plan_resolve'], 'properties': {**INPUTS['plan_resolve']['properties'],
    'node': obj(dict(collection=S, id=S))}}
INPUTS['design_read'] = obj(dict(expected=EXPECTED, readPage=READ_PAGE, operationId=UUID), ['expected'])
IMPLEMENTATION_EXPECTED = obj(dict(session=EXPECTED,controlRevision=dict(type='integer',minimum=0),
    roundId=UUID,bindingRef=nullable(dict(type='object')),claimRef=nullable(dict(type='object')),authorizationRevision=nullable(NUM)))
for operation in IMPLEMENTATION_WRITES:
    INPUTS[operation] = obj(dict(expected=IMPLEMENTATION_EXPECTED,operationId=UUID,payload=dict(type='object')))
for suffix in ('read','review_request','resolve','history'):
    fields=dict(expected=EXPECTED,roundId=UUID)
    required=['expected','roundId']
    if suffix=='history': fields['cursor']=nullable(dict(type='integer',minimum=0)); required.append('cursor')
    else: fields['readPage']=READ_PAGE
    if suffix=='read': fields['operationId']=UUID
    if suffix=='resolve': fields['reference']=dict(type='object');required.append('reference')
    INPUTS['implementation_'+suffix]=obj(fields,required)
COMPLETION_EXPECTED = obj(dict(session=EXPECTED,controlRevision=dict(type='integer',minimum=0),
    roundId=UUID,bindingRef=nullable(dict(type='object')),bcheckRef=nullable(dict(type='object')),authorizationRevision=nullable(NUM)))
for operation in COMPLETION_WRITES:
    INPUTS[operation] = obj(dict(expected=COMPLETION_EXPECTED,operationId=UUID,payload=dict(type='object')))
for suffix in ('read','review_request','resolve','history'):
    fields=dict(expected=EXPECTED,roundId=UUID)
    required=['expected','roundId']
    if suffix=='history': fields['cursor']=nullable(dict(type='integer',minimum=0)); required.append('cursor')
    else: fields['readPage']=READ_PAGE
    if suffix=='read': fields['operationId']=UUID
    if suffix=='resolve': fields['reference']=dict(type='object');required.append('reference')
    INPUTS['completion_'+suffix]=obj(fields,required)
# Only this operation accepts a projection; shared READ_PAGE/other operations stay unchanged.
INPUTS['completion_review_request']['properties']['readView'] = dict(oneOf=[
    obj(dict(kind=dict(const='index'), requestDigest=S), ['kind']),
    obj(dict(kind=dict(const='value'), requestDigest=S, pointer=S))])
from .project_completion_read import view_schema
SELECTED_READS = frozenset(f'{stage}_{verb}' for stage in ('plan','design','implementation','completion') for verb in ('read','resolve','review_request')) | {'revision_read','revision_resolve','assessment_read','outcome_read','handoff_read'}
for operation in SELECTED_READS:
    INPUTS[operation] = {**INPUTS[operation], 'properties': {**INPUTS[operation]['properties'], 'readView': view_schema(), 'readPage': READ_PAGE}}
# Keep the prior Completion index/value request contract.
INPUTS['completion_review_request']['properties']['readView']['oneOf'].extend([
    obj(dict(kind=dict(const='index'),requestDigest=S),['kind']),
    obj(dict(kind=dict(const='value'),requestDigest=S,pointer=S))])

for stage in ('plan','design','implementation','completion'):
    operation=stage+'_history'
    INPUTS[operation]={**INPUTS[operation], 'properties':{**INPUTS[operation]['properties'],
        'cursor':dict(anyOf=[dict(type='null'),dict(type='integer',minimum=0),
            obj(dict(listDigest=dict(type='string',pattern='^[a-f0-9]{64}$'),position=dict(type='integer',minimum=0)))])}}

# Readback of existing operation receipts; omission preserves the old result.
for operation in ('revision_read', 'assessment_read', 'outcome_read', 'plan_read'):
    INPUTS[operation] = {**INPUTS[operation], 'properties': {**INPUTS[operation]['properties'], 'operationId': UUID}}
TARGET_CODE = obj(dict(version=dict(const=1), documentId=UUID, projectId=UUID,
    binding=obj(dict(mode=dict(enum=['legacy-parent','explicit','unset']),revision=dict(type='integer',minimum=0),digest=nullable(S))),
    root=nullable(obj(dict(path=S,identity=nullable(obj(dict(volumeId=S,fileId=S)))))),
    scope=obj(dict(relativeTo=dict(const='code-root'),access=dict(const='read-only'),pathsOutsideRoot=dict(const=False))),
    currentness=obj(dict(state=dict(enum=['current','unavailable','identity-mismatch','unset','unknown']),reason=nullable(S))),
    scan=obj(dict(roleAllowed=dict(type='boolean'),available=nullable(dict(type='boolean')),reason=nullable(S)))))
TARGET_CODE['properties'].update(fileAccess=obj(dict(targetAuthors=dict(type='boolean'),reviewerReports=dict(type='boolean'))),
    fileScope=nullable(dict(type='object')))
OUTPUT = obj({**OUTPUT['properties'], 'mode': dict(enum=['none','draft','adopted','blocked']),
              'expected': nullable(EXPECTED), 'cognition': dict(type='object'),
              'targetCode': nullable(TARGET_CODE), 'presentation': CONTENT, 'revisionData': dict(type='object'), 'metadataRole': S, 'decisionData': dict(type='object'), 'decisionView': dict(type='object'), 'executionData': dict(type='object'), 'designData': dict(type='object'), 'implementationData': dict(type='object'), 'completionData': dict(type='object'), 'handoffData': dict(type='object')}, ['ok', 'mode', 'expected'])
# Project-only error extension; the Draft protocol remains unchanged.
OUTPUT['properties'].update(fileData=dict(type='object'),fixedRead=dict(type='object'),fixedReadUnavailable=S)
OUTPUT['properties'].update(previousValidOffset=dict(type='integer',minimum=0),
    nextValidOffset=dict(type='integer',minimum=0),nearestValidOffset=dict(type='integer',minimum=0),
    sha256=dict(type='string',pattern='^[0-9a-f]{64}$'))
OUTPUT['properties']['error'] = obj(dict(code=S, message=S, details=obj(dict(
    phase=dict(enum=['validation','precondition','evidence','publication','readback','internal']), issues=dict(type='array',maxItems=20,items=obj(dict(
        path=S, condition=S, expected=S, actualCount=dict(type='integer',minimum=0),
        limit=dict(type='integer',minimum=0), unit=S, relatedPath=S, actionIdDigest=dict(type='string',pattern='^[0-9a-f]{64}$'),
        nextActor=dict(enum=['reviewer','author','strategy','operator','author/strategy']),
        state=dict(enum=['mismatch','unverified','unavailable','not-run']), blockedBy=S,
        recovery=obj(dict(kind=dict(enum=['correct-input','read-current','read-receipt','report-limit']),
                          operation=S,guide=S))),
        ['path','condition','expected'])),
    truncated=dict(type='boolean'), totalCount=dict(type='integer',minimum=0), saved=dict(const=False),
    primaryIssueIndex=dict(type='integer',minimum=0,maximum=19),
    validationScope=dict(enum=['first-failure','independent-checks'])),
    ['phase','issues','truncated'])), ['code','message'])
OUTPUT['properties']['effect'] = obj(dict(state=dict(enum=['not-executed','committed','unknown']), operation=S))
OUTPUT['properties']['diagnosticContext'] = obj(dict(traceId=UUID, operation=S))
OUTPUT['properties']['readWith'] = S


# Pure Project declarations. Business validation/authority stays with each owner.
HASH = dict(type='string', pattern='^[0-9a-f]{64}$')
RECORD_REF = obj(dict(kind=S,id=UUID,revision=dict(type='integer',minimum=1),digest=HASH))
OBSERVATION_REF = obj(dict(kind=dict(const='observation'),id=UUID,revision=dict(type='integer',minimum=1),digest=HASH))
OBSERVATION_REFS = dict(type='array',items=OBSERVATION_REF)
PROPOSAL_REF = obj(dict(id=UUID,revision=dict(type='integer',minimum=1),digest=HASH))
OUTCOME_REF = obj(dict(id=S,revision=dict(type='integer',minimum=1),acceptedBasisDigest=HASH,contentDigest=HASH))


def enum(*values): return dict(enum=list(values))
def items(item, **bounds): return dict(type='array',items=item,**bounds)
TEXTS = items(S)
REFS = items(RECORD_REF)
VERDICT = enum('PASS','FAIL','REVIEW_REQUIRED')
FIDELITY = enum('sufficient','insufficient','unknown')
from .project_cross_installation import schema as cross_installation_schema
LINEAGE = obj(dict(conclusion=enum('sufficient','unknown'),reason=S,acceptedResolutions=TEXTS,crossInstallationDeclaration=cross_installation_schema()),['conclusion','reason'])


def observation_schema():
    return obj(dict(method=S,scope=S,source=S,publicationVintage=S,observedAt=dict(type='string',format='date-time'),
        availability=enum('available','unavailable','unknown'),claim=S,limitations=S,acIds=TEXTS,
        classification=enum('observation','substantive-contribution')))






def declared_fields(op):
    """Explicit shapes selected by operation, not inferred from runtime data."""
    import copy
    p={}
    if op in REVISION_WRITES:
        base=obj(dict(documentId=UUID,projectId=UUID,instanceId=UUID,definitionDigest=HASH,
                      bindingRevision=NUM,stateRevision=NUM,stateDigest=HASH))
        p['expected']=obj(dict(session=EXPECTED,base=base,proposal=nullable(PROPOSAL_REF),controlRevision=NUM))
    if op=='revision_save':
        p.update(mappingIntent=items(obj(dict(key=S,reason=S,predecessors=TEXTS,contextUnchanged=dict(type='boolean')))),
            lineage=obj(dict(predecessorProposalRef=nullable(HASH),relations=items(obj(dict(
                priorChangeRefs=TEXTS,newChangeRefs=TEXTS,relation=enum('carried','modified','excluded','unknown'),reason=S,priorFindingRefs=TEXTS))))))
    if op=='revision_review':
        from .project_revision_review import input_schema
        p['response']=input_schema()
    if op=='revision_history':p['cursor']=nullable(obj(dict(currentHash=HASH,nextHash=HASH)))
    if op=='revision_resolve':p['reference']=obj(dict(projectId=UUID,documentId=UUID,stateHash=HASH,
        definitionId=S,definitionRevision=NUM,definitionDigest=HASH,cellId=UUID,key=S,
        semanticRevision=NUM,activationId=UUID,assessmentRevision=nullable(NUM)))
    if op.startswith(('assessment_','outcome_')):
        from .project_decisions import input_fields
        p.update(input_fields(op))
    if op in PLAN_WRITES|DESIGN_WRITES|{'plan_delta_preview'}:
        e=copy.deepcopy(PLAN_EXPECTED)
        e['properties'].update(proposalRef=nullable(RECORD_REF),outcomeRef=nullable(OUTCOME_REF))
        p['expected']=e
    if op in IMPLEMENTATION_WRITES|COMPLETION_WRITES:
        e=copy.deepcopy(IMPLEMENTATION_EXPECTED if op in IMPLEMENTATION_WRITES else COMPLETION_EXPECTED)
        for field in ('bindingRef','claimRef','bcheckRef'):
            if field in e['properties']:e['properties'][field]=nullable(RECORD_REF)
        p['expected']=e
    if op.endswith('_resolve') and op.startswith(('plan_','design_','implementation_','completion_')):
        p['reference']=RECORD_REF
    if op.startswith('plan_'):
        p.update(plan_input_fields(op))
    if op in DESIGN_WRITES:
        from .project_design import input_payload
        p['payload']=input_payload(op)
    if op in IMPLEMENTATION_WRITES:
        from .project_implementation import input_payload
        p['payload']=input_payload(op)
    if op in COMPLETION_WRITES:
        from .project_completion import input_payload
        p['payload']=input_payload(op)
    return p


def plan_input_fields(op):
    from .project_plan_structure import input_schema, RULES
    from .project_verification import result_schema
    if op in ('plan_save','plan_import'):
        mapping=obj(dict(participantId=UUID,authorizationRevision=NUM,sourceRefs=TEXTS))
        legacy=obj(dict(outcomeDigest=HASH,participants=items(mapping),evidenceRefs=REFS,reason=S,unconfirmed=TEXTS,
            resolutions=items(obj(dict(issueRef=S,participantId=UUID,sourceRefs=TEXTS,reason=S)))),
            ['outcomeDigest','participants','evidenceRefs','reason','unconfirmed'])
        fields=dict(plan=dict(type='string',maxLength=1024*1024),acceptanceCriteria=dict(type='string',maxLength=1024*1024),
            testPlan=dict(type='string',maxLength=1024*1024),structure=input_schema(5,RECORD_REF),
            sourceRefs=items(RECORD_REF,maxItems=1024),legacyAttribution=legacy)
        return dict(payload=obj(fields,['plan','acceptanceCriteria','testPlan','structure']))
    if op in ('plan_delta_preview','plan_delta_save'):
        import copy
        payload=copy.deepcopy(INPUTS[op]['properties']['payload'])
        graph=input_schema(5,RECORD_REF)['properties']
        variants=[]
        for item in payload['properties']['ops']['items']['oneOf']:
            fields=item['properties'];kind=fields['op']['const']
            if 'value' in fields:
                if 'collection' in fields:
                    for collection in delta.NODES:
                        branch=copy.deepcopy(item);branch['properties']['collection']=dict(const=collection)
                        branch['properties']['value']=graph[collection]['items'];variants.append(branch)
                    continue
            variants.append(item)
        payload['properties']['ops']['items']['oneOf']=variants
        return dict(payload=payload)
    if op=='plan_source_scan':
        from .project_source_scan import input_schema
        return dict(payload=input_schema())
    if op=='plan_context_capture':return dict(payload=obj(dict(paths=items(S,minItems=1,maxItems=30),acIds=TEXTS)))
    if op=='plan_observation_write':return dict(payload=observation_schema())
    if op=='plan_withdraw':return dict(payload=obj(dict(reason=S)))
    if op=='plan_strategy_feedback_write':return dict(payload=obj(dict(proposalRef=nullable(RECORD_REF),text=S,sourceRefs=REFS,impact=enum('minor','major','unknown'))))
    if op=='plan_feedback_response':return dict(payload=obj(dict(feedbackRef=RECORD_REF,reason=S,evidenceRefs=REFS)))
    if op=='plan_a_check':return dict(payload=obj(dict(verificationVersion=dict(const=2),verdict=VERDICT,reason=dict(type='string',maxLength=1048576),limitations=dict(type='string',maxLength=1048576),verificationResults=items(result_schema(RECORD_REF))),['verificationVersion','verdict','reason']))
    if op=='plan_review_submit':
        from .project_verification import review_schema
        return dict(payload=review_schema('plan-review',RECORD_REF))
    return {}


def public_input(op, *, display=False):
    """Project transport declaration; never mutate shared Core/Draft schemas."""
    import copy
    from .project_plan_read import READABLE_OPERATIONS
    schema = copy.deepcopy(INPUTS[op])
    if op=='list':
        from .draft_protocol import DEFINITION_INPUT
        schema=copy.deepcopy(DEFINITION_INPUT)
    from .project_work_schema import OPERATIONS as COMMON_OPS
    if op not in COMMON_OPS:schema['properties'].update(copy.deepcopy(declared_fields(op)))
    def prose_limits(node,key=''):
        if type(node) is not dict:return
        if key in ('operatorCheck','displaySummary'):return
        prose={'reason','hypothesis','claim','limitations','limits','selectionReason','nonContribution',
            'counterexamples','unknowns','necessity','alternative','transformation','reviewedScope','scope','text','actual','description'}
        if key in prose and node.get('type')=='string' and node.get('maxLength',4000)==4000 and 'enum' not in node and 'const' not in node:
            node['maxLength']=1024*1024
        for k,v in node.get('properties',{}).items():prose_limits(v,k)
        if 'items' in node:prose_limits(node['items'],key)
        if key=='sections' and type(node.get('additionalProperties')) is dict:
            node['additionalProperties']['maxLength']=1024*1024
        for label in ('oneOf','anyOf'):
            for branch in node.get(label,[]):prose_limits(branch,key)
    if op in PLAN_WRITES | DESIGN_WRITES | IMPLEMENTATION_WRITES | COMPLETION_WRITES:prose_limits(schema)
    if op in ('plan_delta_preview','plan_delta_save'):
        # Each node occurs in both insert and replace. Share only within this tool.
        from .project_plan_structure import input_schema
        graph=input_schema(5,RECORD_REF)['properties']
        schema['$defs']={name:graph[name]['items'] for name in delta.NODES}
        for branch in schema['properties']['payload']['properties']['ops']['items']['oneOf']:
            fields=branch['properties']
            if 'collection' in fields and 'value' in fields:
                fields['value']={'$ref':'#/$defs/'+fields['collection']['const']}
    if op in READABLE_OPERATIONS:
        schema['properties']['textFormat'] = dict(type='string', enum=['json', 'readable'],
            description='Default json preserves machine JSON. readable returns document text plus exact reusable JSON metadata in the same response.')
    from .project_file_input import FIELDS, schema as file_input_schema
    if op in FIELDS:
        body_required=[k for k in schema['required'] if k in FIELDS[op]]
        schema['properties']['fileInput']=file_input_schema(op)
        schema['required']=[k for k in schema['required'] if k not in FIELDS[op]]
        # Declare the body once. Alternatives constrain presence, not duplicate
        # every nested owner schema in the catalog.
        schema['oneOf']=[dict(required=body_required,**{'not':dict(required=['fileInput'])}),
            dict(required=['fileInput'],**{'not':dict(anyOf=[dict(required=[k]) for k in FIELDS[op]])})]
        if display:
            del schema['oneOf']
            for key in (*FIELDS[op],'fileInput'):
                field=schema['properties'][key]
                field['description']=field.get('description','')+' Body '+', '.join(body_required)+' OR fileInput (exclusive).'
    from .project_fixed_read import OPERATIONS as FIXED_READS,schema as fixed_schema
    if op in FIXED_READS:
        old=copy.deepcopy(schema)
        alternate=obj(dict(fixedRead=fixed_schema(),**{k:copy.deepcopy(v) for k,v in schema['properties'].items() if k in ('readView','readPage','textFormat')}),['fixedRead'])
        schema['properties']['fixedRead']=fixed_schema();schema['required']=[];schema['oneOf']=[old,alternate]
    if display:
        from .project_work_schema import share_definitions
        if 'fileInput' in schema['properties']:
            manifest=schema['properties']['fileInput']
            descriptor=manifest['properties']['objectFile']
            schema.setdefault('$defs',{})['FileDescriptor']=descriptor
            manifest['properties']['objectFile']={'$ref':'#/$defs/FileDescriptor'}
            manifest['properties']['textFiles']['items']['properties']['file']={'$ref':'#/$defs/FileDescriptor'}
        if op=='submission_save':
            from .project_work_domain import document_description
            from .project_work_outcome import document_description as outcome_description
            documents=schema['properties']['payload']['oneOf'][0]['properties']['documents']
            documents['description']+=' '+document_description()+' '+outcome_description()
        schema=share_definitions(schema)
    return schema


def share_transport_input(schema,op):
    """Share the existing selected-read and Target scope owners in one tool.

    Called only after display/auth composition. Validation inputs stay intact.
    """
    import copy
    result=copy.deepcopy(schema)
    from .project_fixed_read import OPERATIONS as FIXED_READS
    if op in FIXED_READS:
        ordinary,alternate=result['oneOf']
        result.setdefault('$defs',{})['SelectedRead']=ordinary
        def pointer(key):return {'$ref':'#/$defs/SelectedRead/properties/'+key}
        for key in ordinary['properties']:result['properties'][key]=pointer(key)
        for key in alternate['properties']:
            if key in ordinary['properties']:alternate['properties'][key]=pointer(key)
        result['oneOf']=[{'$ref':'#/$defs/SelectedRead'},alternate]
        result['$defs']['FixedRead']=result['properties']['fixedRead']
        result['properties']['fixedRead']={'$ref':'#/$defs/FixedRead'}
        alternate['properties']['fixedRead']={'$ref':'#/$defs/FixedRead'}
    if op in ('target_read','target_write'):
        common=('scope','area','path','remote','auth','offset','maxBytes','sha256','operationId','content','expectedSha256')
        for key in common:
            if key not in result['properties']:continue
            name='Target'+key.title()
            result.setdefault('$defs',{})[name]=result['properties'][key]
            result['properties'][key]={'$ref':'#/$defs/'+name}
            for row in result['oneOf']:
                if key in row['properties']:row['properties'][key]={'$ref':'#/$defs/'+name}
    return result


def public_output(op, source=None):
    from .project_plan_read import READABLE_OPERATIONS
    if op in READABLE_OPERATIONS: return None
    source = OUTPUT if source is None else source
    if 'oneOf' in source or 'anyOf' in source:
        return dict(type='object', anyOf=[public_output(op, x) for x in source.get('anyOf', source.get('oneOf'))])
    result = {k: v for k, v in source.items() if k in ('type', 'required', 'additionalProperties')}
    def shallow(item):
        value={k:v for k,v in item.items() if k in ('type','enum','const')}
        if 'anyOf' in item or 'oneOf' in item:
            value['anyOf']=[shallow(branch) for branch in item.get('anyOf',item.get('oneOf'))]
        return value
    if 'properties' in source:
        result['properties'] = {name: shallow(item) for name,item in source['properties'].items()}
    return result


def validate(op, args):
    from .project_work_schema import OPERATIONS, validate as common_validate
    retired = set(REVISION_WRITES) | set(DECISION_WRITES) | set(PLAN_WRITES) | set(DESIGN_WRITES) | set(IMPLEMENTATION_WRITES) | set(COMPLETION_WRITES) | {"handoff_publish"}
    if op in retired - {"plan_source_scan"}:
        from .project_plan_validation import require
        require(False,"/operation","retired-contract","Use work_read / submission_read; obtain the published common tool definition with kmad_draft_list(schemaFor=exact tool name)","CONTRACT_UPGRADE_REQUIRED")
    if op in OPERATIONS:
        if "fileInput" in args:
            from .project_file_input import validate as file_validate
            file_validate(op,args)
            validate_shape(args,public_input(op));return
        return common_validate(op,args,EXPECTED)
    if op.startswith(('plan_','design_','implementation_','completion_','revision_','assessment_','outcome_','handoff_')):
        from .project_plan_validation import require
        require(False,'/operation','retired-contract','Use common history_read for preserved history and work_read for current work','CONTRACT_UPGRADE_REQUIRED')
    ds.need(op in INPUTS)
    from .project_plan_validation import require
    require(type(args) is dict,'/','type','object')
    payload=args.get('payload')
    if isinstance(payload,dict):
        version=None;field=None
        if op in ('plan_save','plan_import') and isinstance(payload.get('structure'),dict):
            field='structure/contractVersion';version=payload['structure'].get('contractVersion');wanted=5
        elif op=='design_submit':
            field='dependencyContractVersion';version=payload.get(field);wanted=4
        elif op in ('plan_a_check','plan_review_submit','design_evaluate','implementation_submit','implementation_evaluate','completion_submit','completion_evaluate'):
            field='verificationVersion';version=payload.get(field);wanted=2
        if field:
            require(type(version) is int and version==wanted,'/payload/'+field,'version',str(wanted),'VERIFICATION_CONTRACT_UPGRADE_REQUIRED')
    current_writes={'plan_save','plan_import','plan_a_check','plan_review_submit','design_submit','design_evaluate',
        'implementation_submit','implementation_evaluate','completion_submit','completion_evaluate'}
    if isinstance(payload,dict) and op in current_writes:
        from .project_plan_structure import payload_limits
        payload_limits(payload)
        validate_shape(payload,declared_fields(op)['payload'],'/payload')
    if type(args) is dict and 'fixedRead' in args:
        from .project_fixed_read import OPERATIONS as FIXED_READS
        ds.need(op in FIXED_READS,'INVALID_INPUT');validate_shape(args,public_input(op));return
    if op in ('target_read','target_write'):
        from .project_target_files import validate as file_validate
        return file_validate(op,args)
    raw = ds.encode(args)
    if op in PLAN_WRITES | DESIGN_WRITES | IMPLEMENTATION_WRITES | COMPLETION_WRITES | {'plan_delta_preview'}:
        from .project_plan_validation import require, WRITE_LIMIT
        require(len(raw) <= WRITE_LIMIT, '/', 'encodedSize', 'bounded request', 'SIZE_LIMIT', limit=WRITE_LIMIT, unit='bytes')
    if op in ('plan_delta_save','plan_delta_preview'):
        from .project_plan_delta import size
        require(size(args) <= 32768, '/', 'limit', 'bounded delta envelope', 'SIZE_LIMIT', limit=32768, unit='bytes')
    ds.decode(raw, 16*1024*1024)
    from .project_file_input import FIELDS,validate as file_validate
    has_files='fileInput' in args
    if has_files:file_validate(op,args)
    required = [k for k in INPUTS[op]['required'] if not has_files or k not in FIELDS[op]]
    require(set(required)<=set(args), '/', 'required', 'required members: '+', '.join(k for k in required if k not in args))
    require(set(args)<=set(INPUTS[op]['properties']) | ({'fileInput'} if has_files else set()),
            '/', 'members', 'documented members only')
    if op in ('revision_read', 'assessment_read', 'outcome_read', 'plan_read') and 'operationId' in args:
        ds.uid(args['operationId'])
    if 'readView' in args:
        from .project_completion_read import validate_view
        ds.need(op in SELECTED_READS)
        ds.need(op=='completion_review_request' or args['readView'].get('version')==1)
        validate_view(args['readView'])
        ds.need('readPage' not in args or (type(args['readPage']) is dict and 'field' not in args['readPage']))
    if 'readPage' in args:
        page = args['readPage']
        ds.need(type(page) is dict and {'offset'} <= set(page) <= {'offset','contentDigest','field'})
        ds.integer(page['offset'],0)
        if 'contentDigest' in page:
            from .project_revision import hexhash
            hexhash(page['contentDigest'])
        if 'field' in page: ds.need(page['field'] in ('plan','acceptanceCriteria','testPlan'))
    if 'expected' in args:
        e = args['expected']
        if op in PLAN_WRITES | DESIGN_WRITES | IMPLEMENTATION_WRITES | COMPLETION_WRITES | {'plan_delta_preview'}:
            ds.exact(e, (COMPLETION_EXPECTED if op in COMPLETION_WRITES else IMPLEMENTATION_EXPECTED if op in IMPLEMENTATION_WRITES else PLAN_EXPECTED)['properties']); ds.integer(e['controlRevision'],0)
            if op in IMPLEMENTATION_WRITES | COMPLETION_WRITES: ds.uid(e['roundId'])
            if e['authorizationRevision'] is not None: ds.integer(e['authorizationRevision'])
            e=e['session']
        if op in (*REVISION_WRITES,*DECISION_WRITES):
            ds.exact(e, REVISION_EXPECTED['properties']); ds.integer(e['controlRevision'],0); e=e['session']
        ds.exact(e, EXPECTED['properties'])
        for k in EXPECTED['properties']:
            (ds.uid if k.endswith('Id') else ds.integer)(e[k])
    if op.startswith('handoff_'):
        from .project_handoff import validate_input
        validate_input(op, args)
    if 'snapshot' in args: ds.need(args['snapshot'] in ('working', 'saved'))
    if 'content' in args: ds.content(args['content'],input_diagnostics=True)


def validate_shape(value, schema, path=''):
    """Closed transport shapes; errors contain locations/conditions, never values."""
    from .project_plan_validation import require
    def check(ok,condition,expected):require(ok,path or '/',condition,expected)
    if 'not' in schema:
        matches=True
        try:validate_shape(value,schema['not'],path)
        except ds.DraftError:matches=False
        check(not matches,'not','non-conflicting input shape')
    for key in ('oneOf','anyOf'):
        if key in schema:
            count=0;failures=[]
            for branch in schema[key]:
                try:validate_shape(value,branch,path);count+=1
                except ds.DraftError as error:
                    # Explanations use only the published branch, never input keys.
                    score=0
                    if type(value) is dict:
                        score=len(set(branch.get('required',()))-set(value))
                        props=branch.get('properties',{})
                        if branch.get('additionalProperties') is False:score+=len(set(value)-set(props))
                        score+=10*sum('const' in node and value.get(name)!=node['const'] for name,node in props.items())
                    failures.append((score,error))
            if count==0 and failures:
                raise min(failures,key=lambda item:item[0])[1]
            check(count==1 if key=='oneOf' else count>0,key,'one matching input shape')
    kind=schema.get('type')
    types={'object':dict,'array':list,'string':str,'integer':int,'number':(int,float),'boolean':bool,'null':type(None)}
    if kind:check(type(value) in (types[kind] if isinstance(types[kind],tuple) else (types[kind],)),'type',kind)
    if 'const' in schema:check(type(value) is type(schema['const']) and value==schema['const'],'const','declared value')
    if 'enum' in schema:check(value in schema['enum'],'enum','allowed: '+', '.join(str(v) for v in schema['enum']))
    if type(value) is dict:
        check(set(schema.get('required',()))<=set(value),'required','required members: '+', '.join(k for k in schema.get('required',()) if k not in value))
        props=schema.get('properties',{})
        if schema.get('additionalProperties') is False:check(set(value)<=set(props),'members','declared members only')
        for k,v in value.items():
            if k not in props and isinstance(schema.get('additionalProperties'),dict):validate_shape(v,schema['additionalProperties'],path+'/*')
            if k in props:validate_shape(v,props[k],path+'/'+k.replace('~','~0').replace('/','~1'))
    if type(value) is list:
        require(len(value)>=schema.get('minItems',0) and len(value)<=schema.get('maxItems',len(value)),path or '/','length',
                'array within published minItems/maxItems',actualCount=len(value),limit=schema.get('maxItems',schema.get('minItems',0)),unit='items')
        for i,v in enumerate(value):validate_shape(v,schema.get('items',{}),path+'/'+str(i))
    if type(value) is str:
        require(len(value)>=schema.get('minLength',0) and len(value)<=schema.get('maxLength',len(value)),path or '/','length',
                'string within published minLength/maxLength',actualCount=len(value),limit=schema.get('maxLength',schema.get('minLength',0)),unit='codePoints')
        if 'pattern' in schema:
            import re
            check(re.search(schema['pattern'],value) is not None,'pattern','declared pattern')
        if schema.get('format')=='uuid':ds.uid(value)
    if type(value) in (int,float):check(value>=schema.get('minimum',value) and value<=schema.get('maximum',value),'range','declared range')

from .project_work_schema import inputs as common_inputs
INPUTS.update(common_inputs(EXPECTED))
OUTPUT["properties"]["workData"] = dict(type="object")
