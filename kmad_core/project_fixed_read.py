"""Exact existing records retained by the native host session, not a capability."""
import copy
from . import draft_store as ds
from .project_document import ProjectDocument
from .project_location import project_directory_identity

OPERATIONS=frozenset(('revision_resolve','assessment_read','outcome_read','handoff_read',
    'plan_resolve','design_resolve','implementation_resolve','completion_resolve',
    'work_read','submission_read','evaluation_read','history_read','message_read'))


def schema():
    from .draft_protocol import obj, UUID, nullable
    value=obj(dict(sessionId=UUID,documentId=UUID,reference=dict(type='object'),roundId=nullable(UUID)))
    value['properties']['locatorKey']=UUID
    for key,meaning in dict(sessionId='Issuing session id.',documentId='Retained document id.',reference='Exact issued saved reference, not latest.',roundId='Issued round or null.',locatorKey='Issued retained locator, if present.').items():
        value['properties'][key]=dict(value['properties'][key],description=meaning+' Copy issued value.')
    value['description']='Copy issued fixedRead unchanged. Excludes expected/reference/proposalRef/roundId; only readView/readPage/textFormat may accompany it.'
    return value


def locator(state,fixed,check_location=None):
    from .project_protocol import validate_shape
    validate_shape(fixed,schema());ds.need(fixed['sessionId']==state['sessionId'],'SESSION_STALE')
    entries=[v for v in state.get('fixedReadDocuments',[]) if v['documentId']==fixed['documentId']]
    item=next((v for v in entries if v.get('locatorKey')==fixed['locatorKey']),None) if 'locatorKey' in fixed else next((v for v in entries if v.get('legacyLocator', 'locatorKey' not in v)),None)
    ds.need(item is not None,'FIXED_TARGET_NOT_RETAINED')
    from pathlib import Path
    if check_location:
        check_location(item['documentPath'])
    ds.need(project_directory_identity(Path(item['documentPath']).parent)==item['parentIdentity'],'FIXED_TARGET_STALE')
    return item


def issue(state,d,op,args):
    if op not in OPERATIONS:return {}
    reference=args.get('reference') if op.endswith('_resolve') else args.get('proposalRef')
    if args.get('ref'):reference=dict(commonRef=args['ref'],manifestRef=d.document.get('commonStateRef'))
    if op=='handoff_read' and args.get('selector',{}).get('kind')=='event':reference=args['selector']['eventRef']
    if reference is None:return {}
    parent_identity = project_directory_identity(d.path.parent)
    document_path = str(d.path.resolve())
    entry = next((v for v in state.get('fixedReadDocuments', [])
                  if v['documentId'] == d.document['documentId']
                  and v['documentPath'] == document_path
                  and v['parentIdentity'] == parent_identity), None)
    if entry is None:
        single=dict(documentId=d.document['documentId'],documentPath=document_path,
            workspaceId=d.document['workspace']['workspaceId'],projectId=d.document['workspace']['selectedProjectId'],
            parentIdentity=parent_identity)
        minimal=dict(state,fixedReadDocuments=[single])
        oversized=len(ds.encode([single]))>48*1024 or len(ds.encode(minimal))>65536
        return dict(fixedReadUnavailable='SIZE_LIMIT' if oversized else 'FIXED_TARGET_NOT_RETAINED')
    return dict(fixedRead=dict(sessionId=state['sessionId'],documentId=d.document['documentId'],reference=copy.deepcopy(reference),roundId=args.get('roundId'),**({'locatorKey':entry['locatorKey']} if 'locatorKey' in entry else {})))


def acquire(session,state,op,fixed,registry):
    ds.need(op in OPERATIONS and session.connection is not None,'ROLE_CONNECTION_REQUIRED')
    registry.verify(session.connection,op);entry=locator(state,fixed,session.check_location)
    d=ProjectDocument(entry['documentPath'],writable=False);d.participant=session.connection
    d.runtime_paths=session.runtime_paths
    d.project_parent_identity=entry['parentIdentity']
    return d,entry


def record(session,state,d,entry,op,fixed,registry,cancelled=None):
    v=d.document;workspace=v['workspace']
    ds.need(v['documentId']==entry['documentId'] and workspace['workspaceId']==entry['workspaceId'] and
            workspace['selectedProjectId']==entry['projectId'],'FIXED_TARGET_STALE')
    ref=fixed['reference'];rid=fixed['roundId']
    if 'commonRef' in ref:
        from .project_work_store import Store
        store=Store(d);manifest=ref['manifestRef']
        ds.need(manifest is not None,'REFERENCE_NOT_FOUND')
        store.manifest=store.read('manifests',manifest['digest']+'.json',manifest['digest'])
        ds.need(store.manifest['projectId']==store.project and store.manifest['documentId']==v['documentId'],'IDENTITY_MISMATCH')
        return dict(ref=ref['commonRef'],body=store.resolve(ref['commonRef']),historical=True)
    if op=='revision_resolve':
        from .project_revision import resolve
        ds.need(rid is None,'ROUTE_STALE');return resolve(d,ref)
    if op in ('assessment_read','outcome_read'):
        from . import project_decisions as dec,project_revision as rev
        ds.need(rid is None,'ROUTE_STALE');s=rev.current(d);c,_=dec.control(d,s)
        ds.need(any(x['resultRef']==ref for x in c['operations'].values()),'UNKNOWN_REFERENCE')
        return dec.load_proposal(d,s,ref,op.split('_')[0])
    if op=='handoff_read':
        from .project_handoff import operate
        ds.need(rid is None,'ROUTE_STALE')
        def recheck():locator(session.load()[0],fixed,session.check_location);registry.verify(session.connection,op)
        return operate(d,session.expected(state,d),op,dict(taskId=ref['taskId'],selector=dict(kind='event',eventRef=ref)),
            session.connection,registry,cancelled,recheck,session.runtime_paths)
    if op=='plan_resolve':
        from . import project_execution as owner
        c=owner.state(d);owner.validate_ref(ref);ds.need(ref in c['records'][ref['kind']],'UNKNOWN_REFERENCE')
        ds.need(rid is None,'ROUTE_STALE');return owner.load(d,ref)
    if op=='design_resolve':
        from . import project_design as owner
        ds.need(rid is None,'ROUTE_STALE');return owner.read(d,owner.state(d),ref)
    if op=='implementation_resolve':
        from . import project_implementation as owner
        c=owner.state(d);value=owner.read(d,c,ref);content=value['content']
        target=content if 'basis' in content else owner.read(d,c,content['claimRef'])['content']
        ds.need(target['basis']['roundId']==rid,'ROUTE_STALE');return value
    from . import project_completion as owner
    c=owner.state(d);value=owner.read(d,c,ref);content=value['content']
    subject=content['subject'] if 'subject' in content else owner.read(d,c,content['bcheckRef'])['content']['subject']
    ds.need(subject['roundId']==rid,'ROUTE_STALE');return value


def read(session,state,op,args,cancelled=None):
    from .project_participants import Registry
    from .project_adoption import inspect, inspect_loaded
    from .project_completion_read import project
    from .project_plan_read import page
    registry=Registry(session.path);fixed=args['fixedRead'];d,entry=acquire(session,state,op,fixed,registry)
    d._load()
    ds.need(inspect_loaded(d) != 'blocked', 'ADOPTION_INCOMPLETE_OR_MISSING')
    with d._locked():
        mode=inspect(d)
        ds.need(mode != 'blocked', 'ADOPTION_INCOMPLETE_OR_MISSING')
        value=record(session,state,d,entry,op,fixed,registry,cancelled)
        if 'readView' in args:value=project(value,args['readView'],args.get('readPage'))
        else:value=page(value,args.get('readPage'))
    if 'commonRef' in fixed['reference']:
        return dict(ok=True,mode=mode,expected=None,fixedRead=copy.deepcopy(fixed),workData=dict(value=value))
    field=dict(revision='revisionData',assessment='decisionData',outcome='decisionData',handoff='handoffData',
        plan='executionData',design='designData',implementation='implementationData',completion='completionData')[op.split('_')[0]]
    return dict(ok=True,mode=mode,expected=None,fixedRead=copy.deepcopy(fixed),**{field:value})
