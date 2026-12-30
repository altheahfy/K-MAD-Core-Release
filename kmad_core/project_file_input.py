"""File bodies for existing formal writers. No new writer, receipt or store."""
import copy
from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
import hashlib

from . import draft_store as ds
from .project_target_files import Files, ancestors, read_handle, MAX_FILE, utf8

FIELDS = {
    'propose':('content',), 'update':('content',),
    'revision_save':('content','mappingIntent','contributor','lineage'),
    'revision_review':('response',),
    'assessment_save':('contentInput','declaredAuthor'), 'outcome_save':('contentInput','declaredAuthor'),
    **{op:('payload',) for op in ('handoff_publish','plan_save','plan_import','plan_delta_save',
        'plan_observation_write','plan_context_capture','plan_strategy_feedback_write','plan_feedback_response',
        'plan_a_check','plan_review_submit','design_submit','design_evaluate',
        'implementation_submit','implementation_evaluate','completion_submit','completion_evaluate')},
}
from .project_work_schema import WRITES as COMMON_WRITES
FIELDS.update({op:('payload',) for op in COMMON_WRITES})
_current=ContextVar('formal_file_body',default=None)
_validation_input=ContextVar('formal_validation_input',default=None)


def schema(op=None):
    from .draft_protocol import obj
    f=obj(dict(area=dict(enum=['target','review']),path=dict(type='string',minLength=1,maxLength=1024),
        sha256=dict(type='string',pattern='^[a-f0-9]{64}$'),bytes=dict(type='integer',minimum=0,maximum=MAX_FILE)))
    pointer=dict(type='string',minLength=1,maxLength=4096)
    if op:
        leaves=sorted({path[-1] for path in prose_paths(op)})
        pointer['description']=('JSON pointer to an existing empty body string with leaf name '+', '.join(leaves)+'. Use array indices. No ref/id paths, new keys or structural edits.' if leaves else 'No eligible textFiles pointers for this operation; omit textFiles.')
    f['description']='Target read area/path/hash/UTF-8 bytes; area-relative. S/A=target, R=review. Must still match.'
    return obj(dict(version=dict(const=1,description='v1; files total <=4 MiB. objectFile contains body (e.g. payload), no expected/auth/operationId/version.'),objectFile=f,textFiles=dict(type='array',maxItems=31,description='Optional empty-prose replacements, no structure/identity edits.',
        items=obj(dict(pointer=pointer,file=f)))),['version','objectFile'])


def validate(op,args):
    from .project_protocol import validate_shape
    ds.need(op in FIELDS,'INVALID_INPUT')
    ds.need(not any(k in args for k in FIELDS[op]),'INVALID_INPUT')
    validate_shape(args['fileInput'],schema())


@contextmanager
def context(d,session,enabled=False):
    with ExitStack() as stack:
        from .project_source_scan import _effect
        effect_token=_effect.set(dict(handles=stack,observations={},files={})) if enabled and _effect.get() is None else None
        token=_current.set((d,session,stack))
        diagnostic_token=_validation_input.set(None)
        try:yield
        except ds.DraftError as exc:
            # Only explain an owner's existing rejection, after its guards ran.
            # Do not turn the public schema into a new compatibility gate.
            submitted=_validation_input.get()
            if exc.code=='INVALID_INPUT' and not hasattr(exc,'issues') and submitted:
                from .project_protocol import public_input,validate_shape
                op,args=submitted
                validate_shape(args,public_input(op))
            raise
        finally:
            _validation_input.reset(diagnostic_token)
            _current.reset(token)
            if effect_token is not None:_effect.reset(effect_token)


def fingerprint_body(args):
    return {'fileInput':args['fileInput']} if 'fileInput' in args else {'payload':args['payload']}


def materialize(op,args):
    _validation_input.set((op,args))
    if 'fileInput' not in args:return args
    validate(op,args);ctx=_current.get();ds.need(ctx is not None,'FILE_INPUT_CONTEXT_REQUIRED')
    d,session,stack=ctx;files=Files(d,session,session.connection);manifest=args['fileInput']
    descriptors=[manifest['objectFile'],*[x['file'] for x in manifest.get('textFiles',[])]]
    ds.need(sum(x['bytes'] for x in descriptors)<=MAX_FILE,'SIZE_LIMIT')
    sources={};paths={}
    for f in descriptors:
        ds.need(f['area']==('review' if session.connection.role=='reviewer' else 'target'),'ROLE_DENIED')
        path=files.path(f['area'],f['path']);key=str(path).casefold()
        ds.need(key not in paths or paths[key][1]==f,'FILE_MANIFEST_CONFLICT');paths[key]=(path,f)
    # Same open handles and namespace guards remain held through the caller's
    # ordinary publish. A local editor cannot change a captured file mid-effect.
    for key,(path,f) in sorted(paths.items()):
        stack.enter_context(ancestors(path.parent))
        from .project_target_binding import root_identity
        ds.need(root_identity(files.root)==files.token['rootIdentity'],'TARGET_ROOT_STALE')
        stream=stack.enter_context(read_handle(path,files.root));raw=stream.read(MAX_FILE+1)
        ds.need(len(raw)==f['bytes'] and hashlib.sha256(raw).hexdigest()==f['sha256'],'FILE_STALE')
        sources[key]=utf8(raw)
    def source(f):return sources[str(files.path(f['area'],f['path'])).casefold()]
    body=ds.decode(source(manifest['objectFile']).encode('utf-8'),MAX_FILE)
    from .project_plan_validation import exact
    exact(body,FIELDS[op],'/fileInput/objectFile');used=[]
    for row in manifest.get('textFiles',[]):
        pointer=row['pointer'];parts=pointer_parts(pointer)
        ds.need(not any(parts[:len(p)]==p or p[:len(parts)]==parts for p in used),'FILE_POINTER_CONFLICT');used.append(parts)
        ds.need(any(len(pattern)==len(parts) and all(a=='*' or a==b for a,b in zip(pattern,parts)) for pattern in prose_paths(op)),'FILE_POINTER_DENIED')
        parent=body
        for part in parts[:-1]:parent=member(parent,part)
        key=parts[-1];ds.need(member(parent,key)=='','FILE_PLACEHOLDER_REQUIRED')
        if type(parent) is list:parent[int(key)]=source(row['file'])
        else:parent[key]=source(row['file'])
    expanded={k:copy.deepcopy(v) for k,v in args.items() if k!='fileInput'};expanded.update(body)
    ds.need(len(ds.encode(expanded))<=MAX_FILE,'SIZE_LIMIT')
    from .project_protocol import validate as validate_input
    validate_input(op,expanded)
    _validation_input.set((op,expanded))
    return expanded


def pointer_parts(pointer):
    ds.need(type(pointer) is str and pointer.startswith('/') and len(pointer)<=4096,'INVALID_POINTER')
    import re
    ds.need(re.search(r'~(?![01])',pointer) is None,'INVALID_POINTER')
    return [p.replace('~1','/').replace('~0','~') for p in pointer[1:].split('/')]


def member(parent,key):
    if type(parent) is dict:ds.need(key in parent,'INVALID_POINTER');return parent[key]
    ds.need(type(parent) is list and key.isdigit() and str(int(key))==key and int(key)<len(parent),'INVALID_POINTER')
    return parent[int(key)]


def prose_pointer(parts):
    # Reference values and machine contracts never become arbitrary text patches.
    denied={'expected','contributor','declaredAuthor','sourceRef','sourceRefs',
        'reference','ref','refs','evidenceRefs','actualRefs','operationId','id','kind','version','revision','uri',
        'ruleId','acId','verdict','result','status','conclusion','fidelity','owner','classification','impact'}
    if any(p in denied or p.endswith(('Ref','Refs','Digest','Id','Ids')) or p in ('sha256','digest') for p in parts):return False
    leaf=next((p for p in reversed(parts) if not p.isdigit() and p!='*'),'')
    return (len(parts)>=3 and parts[-2]=='sections') or leaf in {'text','body','plan','acceptanceCriteria','testPlan','actual','reason','summary','description',
        'hypothesis','limitations','limits','unknowns','counterexamples','selectionReason','nonContribution',
        'claim','scope','observation','excerpt','rationale','intent','detail','notes','purpose','background',
        'problem','objective','context','benefit','risk','users','target','constraints','prohibitions','currentSituation',
        'alternatives','necessity','alternative','transformation','planObligation','unimplemented','unverified','defects','deviations'}


def prose_paths(op):
    from .project_protocol import INPUTS,declared_fields
    from .project_work_schema import OPERATIONS
    fields={**INPUTS[op]['properties'],**({} if op in OPERATIONS else declared_fields(op))};paths=set()
    def visit(node,path):
        if type(node) is not dict:return
        if node.get('type')=='string' and not any(k in node for k in ('enum','const','pattern','format')) and prose_pointer(path):paths.add(tuple(path))
        for k,v in node.get('properties',{}).items():visit(v,[*path,k])
        if type(node.get('additionalProperties')) is dict:visit(node['additionalProperties'],[*path,'*'])
        if 'items' in node:visit(node['items'],[*path,'*'])
        for key in ('oneOf','anyOf'):
            for branch in node.get(key,[]):visit(branch,path)
    for key in FIELDS[op]:visit(fields[key],[key])
    return sorted(paths)
