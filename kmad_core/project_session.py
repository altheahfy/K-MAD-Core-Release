"""Single local GUI routing record; session lock precedes document lock.

The record selects a document but grants no authority. MCP has no routing or
adoption operation. PID creation time prevents stale/reused owner acceptance.
"""
import copy
import os
import ctypes
from ctypes import wintypes
from pathlib import Path
import uuid

from . import draft_store as ds
from .project_document import ProjectDocument, locked, publish, safe_path
from .project_protocol import DECISION_WRITES, validate, REVISION_WRITES, PLAN_WRITES, DESIGN_WRITES, IMPLEMENTATION_WRITES, COMPLETION_WRITES
from .project_adoption import inspect
from .project_adapter import ProjectDefinitionAdapter
from .mcp_http import ReadOperation


def process_start(pid):
    ds.integer(pid)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    h = kernel.OpenProcess(0x1000, False, pid)
    ds.need(bool(h), 'SESSION_OWNER_GONE')
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        code = wintypes.DWORD()
        ds.need(kernel.GetProcessTimes(h, *[ctypes.byref(t) for t in times]) and
                kernel.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259,
                'SESSION_OWNER_GONE')
        return str((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime)
    finally:
        kernel.CloseHandle(h)


def validate_session(s):
    ds.exact(s, ('kind','schemaVersion','sessionId','ownerPid','ownerStartTime','routingEpoch',
                 'documentPath','documentId','projectId','runtime') +
                 (('fixedReadDocuments',) if s.get('schemaVersion') == 2 else ()) +
                 (('selectedParentIdentity',) if 'selectedParentIdentity' in s else ()))
    ds.need(s['kind'] == 'kmad-project-session')
    ds.need(type(s['schemaVersion']) is int and s['schemaVersion'] in (1, 2))
    if s['schemaVersion'] == 2:
        entries = s['fixedReadDocuments']
        ds.need(type(entries) is list and len(entries) <= 32)
        ds.need(len(ds.encode(entries)) <= 48 * 1024 and len(ds.encode(s)) <= 65536)
        ids = set()
        for entry in entries:
            ds.exact(entry, ('documentId','documentPath','workspaceId','projectId','parentIdentity') + (('locatorKey','legacyLocator') if 'locatorKey' in entry else ()))
            if 'locatorKey' in entry:ds.uid(entry['locatorKey']);ds.need(type(entry['legacyLocator']) is bool)
            for key in ('documentId','workspaceId','projectId'): ds.uid(entry[key])
            entrykey=entry.get('locatorKey',entry['documentId'])
            ds.need(entrykey not in ids); ids.add(entrykey)
            # Retained documents may move/disappear. Validate this map as data;
            # only a fixed reader performs filesystem currentness checks.
            ds.need(type(entry['documentPath']) is str and Path(entry['documentPath']).is_absolute()
                    and not entry['documentPath'].startswith(('\\\\','//')))
            ds.exact(entry['parentIdentity'], ('volumeId','fileId'))
            for value in entry['parentIdentity'].values(): ds.text(value, 128)
    ds.uid(s['sessionId']); ds.integer(s['routingEpoch']); ds.integer(s['ownerPid'])
    ds.text(s['ownerStartTime'])
    if s['documentPath'] is None:
        ds.need(all(s[k] is None for k in ('documentId','projectId','runtime')))
    else:
        from .project_instance import recorded
        ds.text(s['documentPath']); recorded(s['documentPath'])
        ds.uid(s['documentId']); ds.uid(s['projectId'])
    selected_parent = s.get('selectedParentIdentity')
    if selected_parent is not None:
        ds.need(s['documentPath'] is not None)
        ds.exact(selected_parent, ('volumeId', 'fileId'))
        for value in selected_parent.values():
            ds.text(value, 128)
    r = s['runtime']
    if r is not None:
        ds.exact(r, ('port','expectedIdentity','ownerPid','ownerStartTime'))
        ds.integer(r['port']); ds.need(r['port'] <= 65535)
        ds.integer(r['ownerPid']); ds.text(r['ownerStartTime'])
        i = r['expectedIdentity']; ds.exact(i, ('instanceId','definitionSource','components'))
        ds.text(i['instanceId']); ds.text(i['definitionSource'])
        ds.exact(i['components'], ('definitionAdapter','panelValidator'))
        ds.need(i['components'] == dict(definitionAdapter='kmad.project-definition.v1',
                                       panelValidator='kmad.project-panel.v1'))


def bound_session(s):
    """Bound the existing record at *every* publisher, including runtime updates.

    GUI operation has priority over retained fixed readers. No document is opened
    here and no additional store is maintained.
    """
    if s['schemaVersion'] == 2:
        entries = s['fixedReadDocuments']
        while entries and (len(entries) > 32 or len(ds.encode(entries)) > 48 * 1024
                           or len(ds.encode(s)) > 65536):
            entries.pop(0)
    return s


class ProjectSession:
    def __init__(self, path, *, writable=False, connection=None, runtime_paths=None,
                 local_route_checks=None, confirming_route=False):
        self.path = safe_path(path)
        self.lockpath = self.path.with_suffix('.lock')
        self.writable = writable
        self.connection = connection
        self.runtime_paths = runtime_paths
        self.local_route_checks = local_route_checks
        self.confirming_route = confirming_route
        if getattr(runtime_paths, 'binding', None):
            self.validate_runtime()
        self.connection_id = str(uuid.uuid4())
        self.server_start = process_start(os.getpid())

    def check_location(self, path, *, source=False):
        from .project_instance import project_path
        return project_path(self.runtime_paths, path, source=source)

    def validate_runtime(self):
        if self.local_route_checks is not None:
            self.runtime_paths.validate_installation(self.path)
        else:
            self.runtime_paths.validate(self.path)

    def load(self):
        s, raw = self._load_state()
        if s['documentPath']:
            self.check_selected_location(s)
        return s, raw

    def _load_state(self):
        if getattr(self.runtime_paths, 'binding', None):
            self.validate_runtime()
        with safe_path(self.path).open('rb') as stream:
            raw = stream.read(65537)
        s = ds.decode(raw, 65536); validate_session(s)
        ds.need(process_start(s['ownerPid']) == s['ownerStartTime'], 'SESSION_OWNER_GONE')
        if self.local_route_checks is not None and not self.confirming_route:
            self.local_route_checks.require(self.connection, s)
        return s, raw

    def initialize(self, owner_pid):
        """Private main host only, after acquiring the installation owner mutex."""
        with locked(self.lockpath):
            old = self.path.read_bytes() if self.path.exists() else None
            s = dict(kind='kmad-project-session', schemaVersion=2, sessionId=str(uuid.uuid4()),
                     ownerPid=owner_pid, ownerStartTime=process_start(owner_pid), routingEpoch=1,
                     documentPath=None, documentId=None, projectId=None, runtime=None,
                     fixedReadDocuments=[])
            publish(self.path, s, old, validate_session)
            return s

    def select_locked(self, s, raw, document=None, *, parent_identity=None):
        if document is not None:
            actual = self.check_location(document.path)
            ds.need(parent_identity is None or parent_identity == actual, 'PROJECT_LOCATION_CHANGED')
            parent_identity = actual
        s = copy.deepcopy(s); s['routingEpoch'] += 1; s['runtime'] = None
        s['documentPath'] = str(document.path.resolve()) if document else None
        s['documentId'] = document.document['documentId'] if document else None
        s['projectId'] = document.document['workspace']['selectedProjectId'] if document else None
        s['schemaVersion'] = 2
        s['selectedParentIdentity'] = parent_identity
        entries = s.setdefault('fixedReadDocuments', [])
        if document:
            entry = dict(documentId=s['documentId'], documentPath=s['documentPath'],
                         workspaceId=document.document['workspace']['workspaceId'],
                         projectId=s['projectId'], parentIdentity=parent_identity)
            prior=next((x for x in entries if all(x.get(k)==v for k,v in entry.items())),None)
            if prior is None:
                entry.update(locatorKey=str(uuid.uuid4()),legacyLocator=False)
                entries.append(entry)
            # Never retarget or evict an older locator merely because IDs match.
        bound_session(s)
        publish(self.path, s, raw, validate_session)
        return s

    @staticmethod
    def expected(s, document):
        v = document.document; w = v['workspace']; p = w['projects'][0]
        return dict(sessionId=s['sessionId'], routingEpoch=s['routingEpoch'],
                    documentId=v['documentId'], documentRevision=v['documentRevision'],
                    **ds.expected(w, p))

    def check_selected_location(self, s):
        identity = self.check_location(s['documentPath'])
        ds.need(s.get('selectedParentIdentity') == identity, 'PROJECT_LOCATION_CHANGED')
        return identity

    def document(self, s):
        ds.need(s['documentPath'] is not None, 'NO_PROJECT')
        parent_identity = self.check_selected_location(s)
        d = ProjectDocument(s['documentPath'], writable=self.writable or self.connection is not None)
        d.participant = self.connection
        d.runtime_paths = self.runtime_paths
        d.project_parent_identity = parent_identity
        return d

    def check(self, s, d):
        ds.need(d.document['documentId'] == s['documentId'] and
                d.document['workspace']['selectedProjectId'] == s['projectId'], 'ROUTE_STALE')
        self.check_selected_location(s)

    def execute(self, op, args, cancelled=None):
        from .project_participants import WRITES
        from .project_diagnostics import finalize
        role = self.connection.role if self.connection else None
        with ds.operation_effect(op, write=op in WRITES or op in ('update', 'save'), role=role):
            return finalize(self._execute_scoped(op, args, cancelled), op)

    def _execute_scoped(self, op, args, cancelled=None):
        if op == 'list':
            from .project_target_binding import prepare_read
            try:
                validate(op,args)
                prepared=prepare_read(self)
                from contextlib import nullcontext
                from .project_participants import Registry
                with Registry(self.path).lock():
                    if self.connection: Registry(self.path).verify(self.connection,op)
                    return self._execute(op,args,cancelled,target_read=prepared)
            except ds.DraftError as exc:return dict(**exc.payload(),mode='blocked',expected=None)
            except (OSError, ValueError, TypeError, KeyError):
                ds.effect_started()
                return dict(ok=False,mode='blocked',expected=None,error=dict(code='PROJECT_UNAVAILABLE',message='Project/session could not be validated'))
        if op == 'plan_source_scan':
            try:
                from .project_work_scan import execute
                return execute(self, args, cancelled)
            except ds.DraftError as exc:
                return dict(**exc.payload(),mode='blocked',expected=None)
            except (OSError, ValueError, TypeError, KeyError):
                ds.effect_started()
                return dict(ok=False,mode='blocked',expected=None,
                            error=dict(code='SCAN_UNAVAILABLE',message='Source scan unavailable'))
        if op == 'cognition' and self.connection is not None:
            try:
                validate(op,args)
                return self.cognition(args)
            except ds.DraftError as exc:return dict(**exc.payload(),mode='blocked',expected=None)
        if self.connection is not None or op.startswith(('plan_', 'design_', 'implementation_', 'completion_')):
            from .project_participants import Registry
            try:
                with Registry(self.path).lock():
                    if self.connection is not None: Registry(self.path).verify(self.connection, op)
                    return self._execute(op, args, cancelled)
            except ds.DraftError as exc:
                return dict(**exc.payload(), mode='blocked', expected=None)
            except (OSError, ValueError, TypeError, KeyError):
                ds.effect_started()
                return dict(ok=False, mode='blocked', expected=None,
                            error=dict(code='CREDENTIAL_UNAVAILABLE', message='Connection credentials could not be validated'))
        return self._execute(op, args, cancelled)

    def _execute(self, op, args, cancelled=None, target_read=None):
        mode = 'blocked'
        try:
            if self.local_route_checks is None:
                validate(op, args)
            ds.need(not op.startswith('handoff_') or self.connection is not None, 'ROLE_CONNECTION_REQUIRED')
            ds.need(op not in PLAN_WRITES | DESIGN_WRITES | IMPLEMENTATION_WRITES | COMPLETION_WRITES | {'plan_delta_preview'} or self.connection is not None, 'ROLE_CONNECTION_REQUIRED')
            ds.need(op not in ('update','save',*REVISION_WRITES,*DECISION_WRITES) or self.writable or self.connection is not None, 'READ_ONLY')
            if op == 'cognition': return self.cognition(args)
            with locked(self.lockpath):
                s, _ = self.load()
                if self.local_route_checks is not None:
                    validate(op, args)
                if 'fixedRead' in args:
                    from .project_fixed_read import read
                    return read(self,s,op,args,cancelled)
                if s['documentPath'] is None:
                    mode = 'none'
                    ds.need(op == 'list', 'NO_PROJECT')
                    return dict(ok=True, mode=mode, expected=None, targetCode=None, projects=[], selectedProjectId=None)
                d = self.document(s)
                from .project_file_input import context as file_context, materialize
                if getattr(self.runtime_paths, 'binding', None):
                    # A current selection is still subject to protection if its
                    # body was replaced after the initial native Open.
                    d._load(validate_target=False)
                    self.check(s, d)
                with d._locked(), file_context(d,self,'fileInput' in args):
                    d._load(); self.check(s, d)
                    if op in ('update','save',*REVISION_WRITES,*DECISION_WRITES) and self.connection is None:
                        ds.need(not d.document.get('execution',{}).get('records',{}).get('proposal'), 'ROLE_CONNECTION_REQUIRED')
                    from .project_work_schema import OPERATIONS as COMMON_OPS, WRITES as COMMON_WRITES
                    if op in COMMON_OPS:
                        from .project_work import Owner, operate
                        from .project_participants import Registry
                        expected = self.expected(s,d)
                        e = args['expected']['session'] if op in COMMON_WRITES else args['expected']
                        ds.need(all(e[k]==expected[k] for k in ('sessionId','routingEpoch','documentId','workspaceId','projectId')), 'ROUTE_STALE')
                        request_digest=ds.digest(dict(operation=op,arguments=args)) if op in COMMON_WRITES else None
                        if op in COMMON_WRITES:
                            owner=Owner(d,self.connection,Registry(self.path),self)
                            receipt=owner.store.operation(args['operationId'])
                            if receipt['receipt']:
                                ds.need(receipt['receipt']['inputDigest']==request_digest and receipt['receipt']['writer']==owner.writer,'OPERATION_CONFLICT')
                                if receipt['state']=='committed':return dict(ok=True,mode='adopted' if d.document['adoptionRef'] else 'draft',expected=expected,workData=dict(value=receipt['receipt']['result'],expected=owner.expected(expected),operationId=args['operationId']))
                        if op in COMMON_WRITES:ds.need(e==expected,'STALE')
                        args=materialize(op,args) if op in COMMON_WRITES else args
                        from .project_work_schema import validate as common_validate
                        from .project_protocol import EXPECTED
                        common_validate(op,args,EXPECTED)
                        if op in ('project_upgrade_read','project_upgrade'):
                            from .project_legacy_read import snapshot, upgrade
                            owner=Owner(d,self.connection,Registry(self.path),self)
                            value=snapshot(d) if op=='project_upgrade_read' else upgrade(owner,args,cancelled,request_digest)
                            return dict(ok=True,mode='adopted' if d.document['adoptionRef'] else 'draft',expected=self.expected(s,d),workData=dict(value=value,expected=owner.expected(self.expected(s,d))))
                        ds.need(d.document.get('schemaVersion')==4,'CONTRACT_UPGRADE_REQUIRED','Use project_upgrade_read and project_upgrade; legacy history is preserved.')
                        value=operate(d,expected,op,args,self.connection,Registry(self.path),self,cancelled,request_digest)
                        from .project_fixed_read import issue
                        return dict(ok=True,mode='adopted' if d.document['adoptionRef'] else 'draft',expected=self.expected(s,d),workData=value,**issue(s,d,op,args))
                    if d.document.get('schemaVersion')!=4 and op=='list':
                        expected=self.expected(s,d)
                        return dict(ok=True,mode='adopted' if d.document['adoptionRef'] else 'draft',expected=expected,
                            workData=dict(upgradeRequired=True,sourceSchema=d.document['schemaVersion'],
                                expected=dict(session=expected,manifestRef=None),nextAction='project_upgrade_read; author project_upgrade only when authorized'),
                            projects=[],selectedProjectId=s['projectId'])
                    mode = inspect(d)
                    ds.need(mode != 'blocked', 'ADOPTION_INCOMPLETE_OR_MISSING')
                    expected = self.expected(s, d)
                    if d.document.get('schemaVersion') == 4 and op == 'list' and mode=='adopted':
                        from .project_work import Owner
                        from .project_participants import Registry
                        # These projections share one locked, read-only document revision.
                        owner=Owner(d,self.connection,Registry(self.path),self,cache_resolved=True)
                        from .project_target_binding import read_projection
                        overview=dict(works=owner.read('work_read',{}),submissions=owner.read('submission_read',{}),messages=owner.read('message_read',{}),domains=owner.m['domainRefs'],expected=owner.expected(expected))
                        from .project_work_domain import presentation
                        overview['presentation']=presentation(owner)
                        return dict(ok=True,mode=mode,expected=expected,workData=overview,targetCode=read_projection(self,s,d,target_read),projects=[],selectedProjectId=s['projectId'])
                    from .project_fixed_read import issue
                    fixed = issue(s,d,op,args)
                    def selected(value):
                        if 'readView' in args:
                            from .project_completion_read import project
                            return project(value,args['readView'],args.get('readPage'))
                        return value
                    if op in ('target_read','target_write'):
                        from .project_target_files import operate
                        result=operate(d,self,op,args,cancelled)
                        return dict(mode=mode,expected=None,fileData=result,ok=result['ok'],**({'error':result['error']} if not result['ok'] else {}))
                    if op != 'list':
                        e = args['expected']['session'] if op in (*REVISION_WRITES,*DECISION_WRITES,*PLAN_WRITES,*DESIGN_WRITES,*IMPLEMENTATION_WRITES,*COMPLETION_WRITES,'plan_delta_preview') else args['expected']
                        ds.need(all(e[k] == expected[k] for k in
                                    ('sessionId','routingEpoch','documentId','workspaceId','projectId')), 'ROUTE_STALE')
                        if op not in (*REVISION_WRITES,*DECISION_WRITES,*PLAN_WRITES,*DESIGN_WRITES,*IMPLEMENTATION_WRITES,*COMPLETION_WRITES,'plan_delta_preview'): ds.need(e == expected, 'STALE')
                    ds.need(cancelled is None or not cancelled.is_set(), 'CANCELLED')
                    if op.startswith('handoff_'):
                        from . import project_handoff
                        from .project_participants import Registry
                        document_raw = d.path.read_bytes()
                        def recheck():
                            current, _ = self.load()
                            ds.need(current == s and d.path.read_bytes() == document_raw, 'STALE')
                            self.check(current, d)
                        value = project_handoff.operate(d, expected, op, args, self.connection,
                            Registry(self.path), cancelled, recheck, self.runtime_paths)
                        return dict(ok=True, mode=mode, expected=expected, handoffData=selected(value),**fixed)
                    if op.startswith(('plan_', 'design_', 'implementation_', 'completion_')):
                        from . import project_execution as execution
                        from .project_participants import Registry
                        ds.need(mode == 'adopted', 'NOT_ADOPTED')
                        if op.startswith('implementation_'):
                            from . import project_implementation
                            value = project_implementation.operate(d, expected, op, args, self.connection, Registry(self.path), cancelled, cache={})
                            return dict(ok=True, mode=mode, expected=self.expected(s,d), implementationData=value,**fixed)
                        if op.startswith('completion_'):
                            from . import project_completion
                            value = project_completion.operate(d, expected, op, args, self.connection, Registry(self.path), cancelled, cache={})
                            return dict(ok=True, mode=mode, expected=self.expected(s,d), completionData=value,**fixed)
                        if op.startswith('design_'):
                            from . import project_design
                            value = project_design.operate(d, expected, op, args, self.connection, Registry(self.path), cancelled, cache={})
                            return dict(ok=True, mode=mode, expected=self.expected(s,d), designData=value,**fixed)
                        value=execution.operate(d,expected,op,args,self.connection,Registry(self.path),cancelled,cache={})
                        return dict(ok=True,mode=mode,expected=self.expected(s,d),executionData=value,**fixed)
                    if op.startswith(('assessment_','outcome_')):
                        from . import project_decisions as dec
                        from . import project_revision as rev
                        ds.need(mode=='adopted','NOT_ADOPTED')
                        if op in DECISION_WRITES:
                            route=dict(sessionId=s['sessionId'],routingEpoch=s['routingEpoch'],connectionId=self.connection_id,serverPid=os.getpid(),serverStartTime=self.server_start,observedAt=rev.now())
                            from .project_lineage import stamp
                            route=stamp(d,route,self.connection)
                            value=dec.mutate(d,expected,op,args,route,cancelled)
                        else:value=dec.read_view(d,expected,op.split('_')[0],args.get('proposalRef'),args.get('cursor'),args.get('operationId'))
                        return dict(ok=True,mode=mode,expected=expected,decisionData=selected(value),**fixed)
                    if op.startswith('revision_'):
                        from . import project_revision as rev
                        ds.need(mode == 'adopted','NOT_ADOPTED')
                        if op in REVISION_WRITES:
                            route=dict(sessionId=s['sessionId'],routingEpoch=s['routingEpoch'],connectionId=self.connection_id,serverPid=os.getpid(),serverStartTime=self.server_start,observedAt=rev.now())
                            from .project_lineage import stamp, independent, current
                            if op=='revision_review' and self.connection is not None:
                                from .project_lineage import key
                                ds.need(key(self.connection.provenance()) not in current(d)['contributors'],'CONTRIBUTOR_REVIEW_DENIED')
                            route=stamp(d,route,self.connection,op!='revision_review')
                            value=rev.mutate(d,expected,op,args,route,cancelled)
                        elif op=='revision_read':value=rev.read_view(d,expected,args['proposalId'],args.get('operationId'))
                        elif op=='revision_history':value=rev.history(d,args['cursor'],args['limit'])
                        else:value=rev.resolve(d,args['reference'])
                        return dict(ok=True,mode=mode,expected=expected,revisionData=selected(value),**fixed)
                    if op == 'read':
                        ds.need(mode != 'adopted','ADOPTED_USE_REVISION_READ','Use kmad_revision_read for current source; kmad_read_cognition for assessments; kmad_revision_history/resolve for history')
                    mapped = {}
                    if op in ('propose','update'):args=materialize(op,args)
                    if op == 'read':
                        mapped = {k: expected[k] for k in ('workspaceId','projectId','selectionEpoch')}
                        mapped['snapshot'] = args['snapshot']
                    elif op != 'list':
                        ds.need(mode == 'draft', 'ALREADY_ADOPTED')
                        mapped = dict(expected={k:expected[k] for k in ds.expected(d.document['workspace'], d.document['workspace']['projects'][0])})
                        if 'content' in args: mapped['content'] = args['content']
                    result = d.operate_locked(op, mapped, cancelled)
                    d._load()
                    from .project_target_binding import read_projection
                    extra={'targetCode':read_projection(self,s,d,target_read)} if op=='list' else {}
                    return dict(**result, **extra, mode=mode, expected=self.expected(s, d), **({'metadataRole':'initial-draft-metadata/non-current'} if mode=='adopted' else {}))
        except ds.DraftError as exc:
            if op in ('plan_delta_preview','plan_delta_save') and hasattr(exc,'issues'):
                exc.validation_scope = 'first-failure'
            return dict(**exc.payload(), mode=mode, expected=None)
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            ds.effect_started()
            return dict(ok=False, mode='blocked', expected=None,
                        error=dict(code='PROJECT_UNAVAILABLE', message='Project/session could not be validated'))

    def cognition_authorization(self):
        from contextlib import contextmanager
        from .project_participants import Registry
        @contextmanager
        def guard():
            if self.connection is None:
                yield
            else:
                registry=Registry(self.path)
                with registry.lock():
                    registry.verify(self.connection)
                    yield
        return guard()

    def cognition(self,args):
        # Capture under both locks, perform HTTP without either, then revalidate.
        from . import project_revision as rev, project_decisions as dec
        with self.cognition_authorization(), locked(self.lockpath):
            s,_=self.load();d=self.document(s)
            with d._locked():
                d._load();self.check(s,d);ds.need(d.document['schemaVersion']==4,'CONTRACT_UPGRADE_REQUIRED');ds.need(inspect(d)=='adopted','NOT_ADOPTED')
                e=self.expected(s,d);ds.need(args['expected']==e,'STALE')
                if d.document['schemaVersion']==4:
                    from .project_work import Owner
                    from .project_work_domain import presentation
                    owner=Owner(d,self.connection,None,self)
                    return dict(ok=True,mode='adopted',expected=e,workData=dict(presentation=presentation(owner),domainRefs=owner.m['domainRefs']))
                r=s['runtime'];ds.need(r is not None,'RUNTIME_UNAVAILABLE')
                ds.need(process_start(r['ownerPid'])==r['ownerStartTime'],'RUNTIME_UNAVAILABLE')
                adapter=ProjectDefinitionAdapter(d.data/'definition.json',s['projectId'])
                source=adapter.source();raw=d.path.read_bytes();assessment=(ds.encode(d.document['revisionState']['assessments']) if d.document['schemaVersion'] in (2,3) else (d.data/'state/assessments.json').read_bytes())
                decision_raw=None;decision_view=None;source_stale=False
                try:
                    decision_state=rev.current(d);decision_control,decision_raw=dec.control(d,decision_state)
                    decision_view=dec.decision_view(d,decision_state,decision_control)
                except ds.DraftError as exc:
                    if exc.code!='SOURCE_STALE':raise
                    # The HTTP cognition reader can still show a noncurrent Matrix.
                    # Do not manufacture a current Outcome or any decision capability.
                    source_stale=True
                ident=r['expectedIdentity'];ds.need(ident['instanceId']==d.document['adoptionRef']['instanceId'] and ident['definitionSource']==adapter.definition_source,'ROUTE_STALE')
        result=ReadOperation(r['port'],ident).run()
        with self.cognition_authorization(), locked(self.lockpath):
            after,_=self.load();ds.need(after==s,'REFRESH_REQUIRED')
            with d._locked():
                d._load();ds.need(raw==d.path.read_bytes() and source==adapter.source(),'REFRESH_REQUIRED')
                actual=ds.encode(d.document['revisionState']['assessments']) if d.document['schemaVersion'] in (2,3) else (d.data/'state/assessments.json').read_bytes()
                ds.need(actual==assessment,'REFRESH_REQUIRED')
                if source_stale:
                    try:rev.current(d)
                    except ds.DraftError as exc:ds.need(exc.code=='SOURCE_STALE','REFRESH_REQUIRED')
                    else:ds.need(False,'REFRESH_REQUIRED')
                else:ds.need(dec.control(d,rev.current(d))[1]==decision_raw,'REFRESH_REQUIRED')
                body=result.get('upstream');ds.need(result['kind']=='cognition' and result['httpStatus'] in (200,409),'RUNTIME_READ_FAILED')
                if source_stale:ds.need(body.get('currentness')=='NON_CURRENT','REFRESH_REQUIRED')
                from .cognition import _load_definition
                wire,_=_load_definition(adapter)
                ds.need(ds.decode(wire,rev.LIMIT)==body['definition'] and ds.decode(assessment,rev.LIMIT)==body['assessment'],'REFRESH_REQUIRED')
                return dict(ok=True,mode='adopted',expected=e,cognition=result,presentation=source['content'],decisionView=decision_view)
