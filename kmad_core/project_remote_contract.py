"""Remote schemas derived from the local catalog; no authority or dispatch here."""
import copy

from . import draft_store as ds
from .draft_protocol import obj, UUID
from .project_connection import input_schema
from .project_mcp import operations_for
from .project_participants import ROLES, WRITES
from .project_protocol import INPUTS, EXPECTED

PROFILE = 'remote-core-v2'
STATIC = {'kmad_read_orientation': 'orientation', 'kmad_read_matrix_guide': 'guide',
          'kmad_read_connection_guide': 'connection_guide'}
HELPERS = {'kmad_remote_input': 'remote_input', 'kmad_remote_result': 'remote_result'}
FAMILIES = ('target', 'revision', 'assessment', 'outcome', 'plan', 'design', 'implementation', 'completion', 'handoff')
OBSERVING = frozenset(('list', 'cognition', 'connection_check'))
# These are reviewed read shapes, not a second dispatch or role registry. A new
# read kind must acquire a projection/effect classification before publication.
READ_SUFFIXES = frozenset(('read', 'history', 'resolve', 'review_request'))


def family(operation):
    from .project_work_schema import OPERATIONS
    if operation in OPERATIONS:return 'work'
    if operation in STATIC.values():
        return 'guide'
    if operation in ('list', 'read', 'propose', 'update', 'save'):
        return 'draft'
    if operation in ('cognition', 'connection_check'):
        return 'cognition'
    prefix, _, suffix = operation.partition('_')
    ds.need(prefix in FAMILIES and (operation in WRITES or suffix in READ_SUFFIXES
                                  or operation in ('plan_delta_preview', 'handoff_list')), 'CATALOG_MISMATCH')
    return 'decision' if prefix in ('assessment', 'outcome') else prefix


def effect(operation):
    family(operation)
    return 'write' if operation in WRITES else 'observation' if operation in OBSERVING else 'read'


def catalog(role=None):
    ds.need(role is None or role in ROLES, 'ROLE_DENIED')
    source = operations_for(False, role=role, common_roles=role is None)
    result = {**STATIC, **source, 'kmad_connection_check': 'connection_check'}
    for operation in result.values():
        family(operation)
    return {**result, **HELPERS}


def roles_for(operation):
    return tuple(role for role in ROLES if operation in catalog(role).values())


def helper_schema(operation):
    if operation == 'remote_result':
        from .project_fixed_read import schema as fixed_schema
        base=dict(action=dict(enum=['status','cancel']),callId=UUID)
        return dict(type='object',properties=dict(**base,expected=EXPECTED,fixedRead=fixed_schema()),required=['action','callId'],
            oneOf=[obj(dict(**base,expected=EXPECTED)),obj(dict(**base,fixedRead=fixed_schema()))])
    names = sorted(operations_for(False, common_roles=True))
    digest = dict(type='string', pattern='^[a-f0-9]{64}$')
    common = dict(uploadId=UUID)
    variants = [
        obj(dict(action=dict(const='start'), **common, tool=dict(enum=names),
                 totalBytes=dict(type='integer', minimum=1, maximum=16*1024*1024), sha256=digest)),
        obj(dict(action=dict(const='append'), **common,
                 offset=dict(type='integer', minimum=0),
                 chunkBase64=dict(type='string', maxLength=4*((256*1024+2)//3)))),
        obj(dict(action=dict(const='execute'), **common, callId=UUID)),
        obj(dict(action=dict(const='discard'), **common)),
    ]
    return dict(type='object', oneOf=variants)


def tool_input(operation, *, header_auth=False, display=False):
    if operation == 'guide':
        from .project_guide import INPUT
        return copy.deepcopy(INPUT)
    if operation == 'connection_guide':
        from .project_connection_guide import INPUT
        return copy.deepcopy(INPUT)
    if operation in STATIC.values():
        return obj(dict(textFormat=dict(enum=['json','readable'])),[])
    if operation in HELPERS.values():
        schema = helper_schema(operation)
        if operation == 'remote_input' and not header_auth:
            schema['oneOf'] = [input_schema(v) for v in schema['oneOf']]
            return schema
        return schema if header_auth else input_schema(schema)
    family(operation)
    from .project_protocol import public_input
    schema = public_input(operation,display=display) if operation in INPUTS else obj({})
    remote = dict(callId=UUID)
    if effect(operation) != 'write':
        remote['page'] = obj(dict(offset=dict(type='integer', minimum=0),
                                  viewDigest=dict(type='string', pattern='^[a-f0-9]{64}$'),
                                  maxBytes=dict(type='integer', minimum=4, maximum=256*1024)), ['offset'])
    schema['properties']['remote'] = obj(remote, [])
    for branch in schema.get('oneOf',[]):
        if 'properties' in branch:branch['properties']['remote']=obj(remote,[])
    result=schema if header_auth else input_schema(schema)
    if display:
        from .project_protocol import share_transport_input
        result=share_transport_input(result,operation)
    return result


def tool_definition(name,operation,*,header_auth=False):
    from .draft_protocol import definition_hint
    from .project_guide import DESCRIPTION, PENDING
    from .project_connection_guide import DESCRIPTION as CONNECTION_DESCRIPTION
    description=(DESCRIPTION if operation=='guide' else CONNECTION_DESCRIPTION if operation=='connection_guide' else
        'Upload bytes only; commit executes the named tool with its original arguments. Unknown effect: recover original receipt.' if operation=='remote_input' else
        PENDING if operation=='remote_result' else
        'Core '+operation+'. Role checks; saving is not approval. remote.callId=operationId. Unknown effect: recover receipt.' if effect(operation)=='write' else
        'Core '+operation+'. Role checks. remote.callId: delivery UUID; remote.page: UTF-8/viewDigest, exclusive with readPage/readView.')
    from .project_connection import share_auth
    return dict(name=name,description=description+definition_hint(name),inputSchema=share_auth(tool_input(operation,header_auth=header_auth,display=True)))


def arguments(operation, value, *, header_auth=False):
    """Check optional/required vocabulary before removing transport extensions.

    Domain validation remains in Core. In particular this function cannot grant
    access merely because an operation is present in the common catalog.
    """
    if operation == 'guide':
        from .project_guide import arguments as guide_arguments
        return guide_arguments(value), {}
    ds.need(type(value) is dict, 'INVALID_INPUT')
    schema = tool_input(operation, header_auth=header_auth)
    if 'oneOf' in schema and all('const' in v.get('properties',{}).get('action',{}) for v in schema['oneOf']):
        matches = [v for v in schema['oneOf'] if v['properties']['action']['const'] == value.get('action')]
        ds.need(len(matches) == 1, 'INVALID_INPUT')
        schema = matches[0]
    ds.need(set(schema['required']) <= value.keys() <= schema['properties'].keys(), 'INVALID_INPUT')
    extension = value.get('remote', {})
    ds.need(type(extension) is dict and set(extension) <= {'callId', 'page'}, 'INVALID_INPUT')
    if 'callId' in extension:
        ds.uid(extension['callId'])
        ds.need(operation not in WRITES or 'operationId' not in value or value['operationId'] == extension['callId'], 'OPERATION_CONFLICT')
    if 'page' in extension:
        ds.need(effect(operation) != 'write' and 'readPage' not in value and 'readView' not in value, 'INVALID_INPUT')
        page = extension['page']
        ds.need(type(page) is dict and {'offset'} <= page.keys() <= {'offset', 'viewDigest', 'maxBytes'}, 'INVALID_INPUT')
        ds.integer(page['offset'], 0)
        ds.need(page['offset'] == 0 or 'viewDigest' in page, 'INVALID_INPUT')
        if 'viewDigest' in page:
            from .project_revision import hexhash
            hexhash(page['viewDigest'])
        ds.need(type(page.get('maxBytes', 256*1024)) is int and 4 <= page.get('maxBytes', 256*1024) <= 256*1024, 'INVALID_INPUT')
    from .project_plan_read import text_format
    text_format(operation, value)
    return {k: v for k, v in value.items() if k not in ('remote', 'textFormat')}, copy.deepcopy(extension)
