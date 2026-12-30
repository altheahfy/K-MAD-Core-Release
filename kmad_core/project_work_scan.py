"""Existing bounded scanner, with common material publication instead of Plan state."""
import time
from . import draft_store as ds
from .project_document import locked
from .project_participants import Registry
from .project_work import Owner, uid, now, check, transaction
from .project_source_scan import document_scope, query_snapshot, validate, refresh
from .project_source_scan import Tools
from .project_target_binding import resolve
from .project_content_identity import scan_identity


def execute(session,args,cancelled=None):
    from .project_protocol import EXPECTED
    from .project_work_schema import validate as contract_validate
    from .project_protocol import validate as validate_public
    validate_public('plan_source_scan',args)
    registry=Registry(session.path)
    with registry.lock(),locked(session.lockpath):
        registry.verify(session.connection,'plan_source_scan')
        state,_=session.load();d=session.document(state)
        with d._locked():
            d._load();session.check(state,d)
            ds.need(d.document['schemaVersion']==4,'CONTRACT_UPGRADE_REQUIRED')
            owner=Owner(d,session.connection,registry,session)
            input_digest=ds.digest(dict(operation='plan_source_scan',arguments=args))
            prior=owner.store.operation(args['operationId'])
            if prior['receipt']:
                check(prior['receipt']['writer']==owner.writer and prior['receipt']['inputDigest']==input_digest,'/operationId','same scan input and writer','OPERATION_CONFLICT')
                if prior['state']=='committed':return dict(ok=True,mode='adopted' if d.document['adoptionRef'] else 'draft',expected=session.expected(state,d),workData=dict(value=prior['receipt']['result'],expected=owner.expected(session.expected(state,d))))
            from .project_file_input import context,materialize
            with context(d,session,'fileInput' in args):args=materialize('plan_source_scan',args)
            contract_validate('plan_source_scan',args,EXPECTED)
            from .project_source_scan import normalized
            args=dict(args,payload=normalized(args['payload']))
            validate(args['payload'],input_diagnostics=True)
            e=session.expected(state,d)
            check(args['expected']==owner.expected(e),'/expected','current routing and manifest','STALE')
            raw=d._loaded_raw;root,binding,metadata=resolve(d)
            project=owner.store.project
    tools=Tools(paths=session.runtime_paths);scope=document_scope(d,session.path,registry.root,root)
    scope.binding_metadata=metadata;scope.explicit_binding=binding['mode']=='explicit'
    try:before,result=query_snapshot(scope,args['payload'],tools,time.monotonic()+30,cancelled)
    except OSError as exc:
        if getattr(exc,'winerror',None)==4551:
            from .project_plan_validation import PlanInputError
            error=PlanInputError('SCAN_TOOL_BLOCKED',[dict(path='/payload/mode',condition='os-application-control',
                expected='Pinned scanner is blocked by OS policy; report the limitation, do not change query data or bypass policy',
                state='unavailable',nextActor='operator',recovery=dict(kind='report-limit',operation='plan_source_scan',guide='plan/source-scan'))],phase='precondition')
            error.message='OS application control blocked the pinned scanner; no Project change was published.'
            raise error from None
        raise
    observation=dict(provenance='host',method='bounded-source-scan/v2',scope=str(root),source=str(d.path),
        publicationVintage=before['context'].get('head') or before['context']['kind'],observedAt=now(),
        availability='available' if result['complete'] else 'unknown',claim='Host scan output',
        limitations='Bounded observation; no semantic verdict',acIds=args['payload']['acIds'],classification='observation',
        files=[dict(path=str(root/r['path']),digest=r['digest']) for r in before['inventory']],
        scan=dict(version=3,binding=binding,request=args['payload'],target=before['context'],result=result,
            coverage=dict(inventory=before['inventory'],excluded=before['excluded'],skipped=before['skipped'],scopeFingerprint=before['scopeFingerprint'])))
    from .plan_governance import digest as scan_digest
    logical=scan_identity(observation['scan']);observation['scan'].update(contentIdentity=logical,contentDigest=scan_digest(logical))
    with registry.lock(),locked(session.lockpath):
        registry.verify(session.connection,'plan_source_scan');current,_=session.load();ds.need(current==state,'ROUTE_STALE')
        with d._locked():
            d._load();ds.need(d._loaded_raw==raw,'STALE');ds.need(resolve(d)[1]==binding,'TARGET_ROOT_STALE')
            if result['complete']:refresh(observation,document=d)
            owner=Owner(d,session.connection,registry,session)
            with transaction(owner,args['operationId'],prior['receipt']):
                body=dict(id=uid(),revision=1,createdAt=now(),provenance=owner.writer,sourceClass='host-observation',content=observation)
                semantic=dict(projectId=project,scope='project-target',scan=logical);ref=None
                from .project_lineage import key as actor_key
                lookup=dict(actor=owner.actor,scan=semantic)
                ref=owner.store.lookup('scan',lookup)
                if ref is None:
                    ref=owner.store.record('material',body,semantic=semantic);owner.store.remember('scan',lookup,ref)
                result=owner.store.commit(args['operationId'],owner.writer,input_digest,
                    dict(materialRef=ref),before_publish=lambda:ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED'))
            return dict(ok=True,mode='adopted' if d.document['adoptionRef'] else 'draft',expected=session.expected(state,d),
                        workData=dict(value=result,expected=owner.expected(session.expected(state,d))))
