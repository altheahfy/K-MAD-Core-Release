"""Closed MCP schemas and adapter-side validation; same store contract."""
from .draft_store import exact, need, content, integer, uid, text, encode, decode, WIRE_LIMIT


def obj(properties, required=None):
    return dict(type='object', properties=properties, additionalProperties=False,
                required=list(properties) if required is None else required)


S = dict(type='string', maxLength=4000)
NAME = dict(type='string', minLength=1, maxLength=200)
ID = dict(type='string', pattern=r'^[A-Za-z][A-Za-z0-9_-]{0,63}$')
UUID = dict(type='string', format='uuid')
NUM = dict(type='integer', minimum=0, maximum=2**53-1)
NULL = dict(type='null')


def nullable(s):
    return dict(anyOf=[s, NULL])


def shape_text(schema):
    """Compact prose of this owner's existing fixed JSON shape, not a new schema."""
    if 'const' in schema:return repr(schema['const'])
    if 'enum' in schema:return '|'.join(str(v) for v in schema['enum'])
    if 'anyOf' in schema:return '|'.join(shape_text(v) for v in schema['anyOf'])
    if 'properties' in schema:return '{'+','.join(k+('' if k in schema.get('required',[]) else '?')+':'+shape_text(v) for k,v in schema['properties'].items())+'}'
    if schema.get('type')=='array':return shape_text(schema['items'])+'[]'+(' max '+str(schema['maxItems']) if 'maxItems' in schema else '')
    return str(schema.get('type','object'))+(' max '+str(schema['maxLength'])+' code points' if 'maxLength' in schema else '')


def array(s, n):
    return dict(type='array', items=s, maxItems=n)


AXIS = obj(dict(id=ID, name=NAME, meaning=S))
SOURCE = obj(dict(id=ID, kind=dict(enum=['user','reference','observation','hypothesis']),
                  locator=S, scope=S, note=S))
CELL = obj(dict(capabilityId=ID, processId=ID, applies=dict(enum=['YES','NO']),
                meaning=S, condition=S, rationale=S, sourceIds=array(ID,128),
                epistemic=dict(enum=['observed','hypothesis','unconfirmed']),
                initialStatus=dict(enum=['unassessed','gap-candidate','achieved-candidate'])))
CONTENT = obj(dict(schemaVersion=dict(const=1), name=NAME,
                   context=obj({k:S for k in ('purpose','target','users','constraints','prohibitions','currentSituation')}),
                   capabilities=array(AXIS,32), processes=array(AXIS,32),
                   sources=array(SOURCE,128), cells=array(CELL,1024)))
for node,meanings in [(AXIS,dict(id='Caller-defined unique stable axis id.',name='Human-readable axis label.',meaning='What this capability/process axis represents.')),
    (SOURCE,dict(id='Unique source id referenced by cells.',kind='Source origin; hypothesis is not observation.',locator='Where the source can be found.',scope='Scope supported by this source.',note='Source context or limits.')),
    (CELL,dict(capabilityId='Existing capability id.',processId='Existing process id.',applies='Applicability judgment, not achievement.',meaning='Meaning of this capability/process intersection.',condition='Applicable condition.',rationale='Why this Cell applies or does not apply.',sourceIds='Existing source ids supporting this Cell.',epistemic='Knowledge status, not proof of achievement.',initialStatus='Initial candidate only; adopted assessment is separate.')),
    (CONTENT,dict(schemaVersion='Fixed Matrix content version 1.',name='Matrix name.',context='User purpose, target, users, constraints, prohibitions and current situation.',capabilities='Capability axes, unique ids.',processes='Process axes, unique ids.',sources='Source inventory for Cell evidence.',cells='Complete capability × process grid, exactly one Cell per pair; referenced ids must exist.'))]:
    for key,meaning in meanings.items():node['properties'][key]=dict(node['properties'][key],description=meaning)
EXPECTED = obj(dict(workspaceId=nullable(UUID), workspaceRevision=NUM, selectionEpoch=NUM,
                    projectId=nullable(UUID), projectRevision=nullable(NUM)))
SELECTION_EXPECTED = obj(dict(workspaceId=nullable(UUID), workspaceRevision=NUM,
                             selectionEpoch=NUM, projectId=NULL, projectRevision=NULL))
INPUTS = {
    'list': obj({}), 'snapshot': obj(dict(workspaceId=nullable(UUID))),
    'new': obj(dict(expected=SELECTION_EXPECTED, name=NAME)),
    'open': obj(dict(expected=SELECTION_EXPECTED, projectId=UUID)),
    'read': obj(dict(workspaceId=UUID, projectId=UUID, selectionEpoch=NUM,
                     snapshot=dict(enum=['working','saved']))),
    'propose': obj(dict(expected=EXPECTED, content=CONTENT)),
    'update': obj(dict(expected=EXPECTED, content=CONTENT)),
    'save': obj(dict(expected=EXPECTED)),
}
# Transport-only optional definition selection; ordinary store list stays {}.
DEFINITION_INPUT=obj(dict(
    schemaFor=dict(type='string',minLength=1,maxLength=128,description='Exact tool name published by this connection. Omit for ordinary list. Returns its complete definition, not business records.'),
    readPage=obj(dict(offset=dict(type='integer',minimum=0,description='UTF-8 byte offset; start at 0, then use nextOffset.'),contentDigest=dict(type='string',pattern='^[0-9a-f]{64}$',description='From first page of the same schemaFor; required after offset 0. Stale content is rejected.')),[])),[])


def definition_arguments(args):
    """Remove only transport display options before the normal list read."""
    need(type(args) is dict)
    return {k:v for k,v in args.items() if k not in ('schemaFor','readPage')}


def definition_result(base,args,catalog):
    """Use the exact published catalog after the ordinary authorized list."""
    if not base.get('ok'):return base
    if 'schemaFor' not in args:
        need('readPage' not in args)
        return base
    name=args['schemaFor'];need(type(name) is str and name in catalog)
    options=args.get('readPage',{})
    need(type(options) is dict and options.keys() <= {'offset','contentDigest'})
    from .project_plan_read import page,result_payload
    result={k:v for k,v in base.items() if k in ('ok','mode','expected','workspaceId','workspaceRevision','selectionEpoch','selectedProjectId')}
    # Page the selected definition only; business data/credentials never enter it.
    maximum=6144
    while True:
        result['toolDefinition']=page(catalog[name],options or dict(offset=0),max_bytes=maximum)
        # Reserve 4 KiB for JSON-RPC/Remote correlation metadata. Actual envelopes
        # are independently measured by the transport acceptance tests.
        if len(encode(result_payload(result)))<=20*1024:return result
        maximum//=2
        need(maximum>=4,'SIZE_LIMIT')


def definition_hint(name):
    return ' Full definition: kmad_draft_list({"schemaFor":"'+name+'"}); per-call: add existing auth. Optional; reuse if already read.'

META = dict(workspaceId=nullable(UUID), workspaceRevision=NUM, selectionEpoch=NUM,
            projectId=UUID, workingRevision=NUM, savedRevision=nullable(NUM),
            dirty=dict(type='boolean'), contentDigest=S)
PROJECT = obj(dict(id=UUID,name=NAME,workingRevision=NUM,savedRevision=nullable(NUM),dirty=dict(type='boolean')))
DIFF = obj(dict(capabilities=obj(dict(added=array(ID,32),removed=array(ID,32))),
                processes=obj(dict(added=array(ID,32),removed=array(ID,32))),
                changedCells=array(array(ID,2),2048)))
OUTPUT = obj(dict(ok=dict(type='boolean'), error=obj(dict(code=S,message=S)),
                  **META, selectedProjectId=nullable(UUID), projects=array(PROJECT,16),
                  selected=nullable(obj(dict(**META,content=CONTENT))),
                  content=CONTENT, snapshot=dict(enum=['working','saved']), revision=NUM,
                  candidateDigest=S, summary=DIFF), ['ok'])
OUTPUT['properties']['toolDefinition']=dict(type='object',description='Complete selected public definition or UTF-8 page; follow nextOffset with the same schemaFor/contentDigest until complete.')
GUIDE_OUTPUT = obj(dict(ok=dict(const=True),guideVersion=dict(const=1),edition=S,source=S,
                        text=dict(type='string',maxLength=65536)))


def validate(operation, arguments):
    need(operation in INPUTS)
    # Also reject non-JSON objects, unsafe numbers, depth/byte excess at adapter boundary.
    decode(encode(arguments), WIRE_LIMIT)
    exact(arguments, INPUTS[operation]['properties'])
    if 'expected' in arguments:
        e = arguments['expected']; exact(e, EXPECTED['properties'])
        for k in ('workspaceRevision', 'selectionEpoch'): integer(e[k],0)
        for k in ('workspaceId','projectId'):
            if e[k] is not None: uid(e[k])
        if e['projectRevision'] is not None: integer(e['projectRevision'])
    if 'content' in arguments: content(arguments['content'])
    if 'name' in arguments: text(arguments['name'],200)
    if 'projectId' in arguments: uid(arguments['projectId'])
    if 'workspaceId' in arguments and arguments['workspaceId'] is not None: uid(arguments['workspaceId'])
    if 'selectionEpoch' in arguments: integer(arguments['selectionEpoch'],0)
    if 'snapshot' in arguments: need(arguments['snapshot'] in ('working','saved'))
