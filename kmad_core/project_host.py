"""Electron-only inherited-channel host. No argv or standard-input API.

The installed main owns fd 3 and the native confirmation. This separates
renderer/MCP calls; it is not authentication against arbitrary same-user code.
"""
import copy
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kmad_core import draft_store as ds
from kmad_core.project_document import ProjectDocument, locked, publish, validate_document, safe_path
from kmad_core.project_session import ProjectSession, process_start, validate_session
from kmad_core import project_adoption as adoption
from kmad_core import project_location as location
from kmad_core.project_adapter import ProjectDefinitionAdapter
from kmad_core.runtime import CognitionServer
from kmad_core.cognition import read_cognition


def current_progress(value):
    """Display facts for one current basis; history never selects a current lane."""
    plan=value.get('executionData',{});design=value.get('designData',{})
    implementation=value.get('implementationData',{});completion=value.get('completionData',{})
    available=value.get('progressCurrent') is True
    context=dict(identity={k:(value.get('expected') or {}).get(k) for k in ('documentId','workspaceId','projectId')},
                 fixedPlanRef=plan.get('fixedRef'),designProposalRef=design.get('proposalRef'),
                 approvedDesignRef=design.get('approvedRef') if design.get('approvedCurrent') else None,
                 roundId=implementation.get('roundId'),bindingRef=implementation.get('implementationExpected',{}).get('bindingRef'))
    stages={k:dict(state='not-started',refs=[]) for k in ('plan','design','implementation','completion')}
    if not available:
        for row in stages.values():row['state']='unknown'
        return dict(context=context,availability='unavailable',activeStage=None,stages=stages)
    stages['plan']=dict(state='completed' if plan.get('fixedCurrent') else 'in-progress',
                        refs=[plan['fixedRef']] if plan.get('fixedCurrent') else [])
    for name,data,approved in [('design',design,'approvedCurrent'),('implementation',implementation,'approvedCurrent')]:
        facts=data.get('progress',{});evaluation=facts.get('evaluation')
        approved_head=data.get(approved) and (name!='design' or data.get('approvedProposal')==data.get('proposalRef'))
        state='completed' if approved_head else 'in-progress' if facts.get('submission') else 'not-started'
        if evaluation and any(r.get('verdict') in ('FAIL','REVIEW_REQUIRED') for r in [evaluation.get('technical',{}),*evaluation.get('ruleResults',[])]):state='needs-attention'
        stages[name]=dict(state=state,refs=[r['ref'] for r in [facts.get('submission'),evaluation,facts.get('approval')] if r and r.get('ref')])
    if completion.get('completedCurrent'):stages['completion']['state']='completed'
    elif completion.get('bcheckRef'):stages['completion']['state']='in-progress'
    if not completion.get('completedCurrent') and any(row.get('storedVerdict') in ('FAIL','REVIEW_REQUIRED')
            for row in completion.get('presentation',{}).get('stages',{}).values()):
        stages['completion']['state']='needs-attention'
    if implementation.get('rounds') and not implementation.get('roundId'):stages['implementation']['state']='needs-attention'
    active=next((k for k,row in stages.items() if row['state']!='completed'),None)
    return dict(context=context,availability='available',activeStage=active,stages=stages)


def parent_pid(pid):
    """Windows venv redirector can be between Electron and the Python host."""
    class Entry(ctypes.Structure):
        _fields_ = [('size',wintypes.DWORD),('usage',wintypes.DWORD),('pid',wintypes.DWORD),
                    ('heap',ctypes.c_size_t),('module',wintypes.DWORD),('threads',wintypes.DWORD),
                    ('parent',wintypes.DWORD),('priority',wintypes.LONG),('flags',wintypes.DWORD),
                    ('exe',wintypes.WCHAR*260)]
    k = ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD,wintypes.DWORD]
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE,ctypes.POINTER(Entry)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.CreateToolhelp32Snapshot(2,0)
    ds.need(h != ctypes.c_void_p(-1).value, 'PRIVATE_CHANNEL_REQUIRED')
    try:
        e = Entry(); e.size = ctypes.sizeof(e)
        found = k.Process32FirstW(h,ctypes.byref(e))
        while found:
            if e.pid == pid: return e.parent
            found = k.Process32NextW(h,ctypes.byref(e))
        return None
    finally: k.CloseHandle(h)


class Host:
    def __init__(self, session_path, owner_pid, runtime_paths=None):
        self.session = ProjectSession(session_path, writable=True, runtime_paths=runtime_paths)
        self.binding = getattr(runtime_paths, 'binding', None)
        self.owner = owner_pid
        self.owner_start = process_start(owner_pid)
        self.server = None
        self.mutex = None
        self.import_snapshot = None
        self.sharing_notice = None
        self.decision_pending = {}
        self.decision_completed = {}
        self.previewed = None
        from kmad_core.project_participants import Registry
        self.registry = Registry(session_path)
        if self.binding:
            self.registry.bound_installation = self.binding['installationId']
        self.design_pending = {}
        self.design_completed = {}
        self.implementation_pending = {}
        self.completion_pending = {}
        self.completion_completed = {}
        self.implementation_completed = {}
        self.implementation_round = None
        self.plan_pending = {}
        self.plan_completed = {}
        self.participant_pending = None
        self.client_settings = None
        self.client_settings_session = session_path
        self.remote_endpoint = None
        self.tunnel = None

    @property
    def manual_remote(self):
        return self.binding is not None and self.binding['slot'] == 'development'

    def attach_remote(self, paths):
        from kmad_core.project_tunnel_native import TunnelManager
        from kmad_core.project_remote_native import NativeRemote
        self.tunnel = TunnelManager(paths.session, paths)
        allow_autostart = not self.manual_remote and (not paths.preview or paths.preview.status()['active'])
        if allow_autostart:
            self.tunnel.autostart()
        self.remote_endpoint = NativeRemote(paths.session, paths)
        if allow_autostart:
            self.remote_endpoint.autostart()

    def start(self, owner_already_held=False):
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.CreateMutexW.restype = wintypes.HANDLE
        identity = str(Path(__file__).resolve().parent).lower() + '|' + str(Path.home()).lower()
        name = 'Local\\KmadProject-' + hashlib.sha256(identity.encode()).hexdigest()
        if not owner_already_held:
            self.mutex = kernel.CreateMutexW(None, True, name)
            ds.need(self.mutex and ctypes.get_last_error() != 183, 'PROJECT_WINDOW_IN_USE')
        self.session.initialize(self.owner)

    def stop_runtime(self):
        if self.server:
            self.server.shutdown(); self.server.server_close(); self.server = None

    def runtime_locked(self, s, d):
        # Common domains are read from the document; legacy projects expose
        # migration/read-only history, never the retired live cognition owner.
        return

    @staticmethod
    def recovery_selection(state):
        return dict(sessionId=state['sessionId'], routingEpoch=state['routingEpoch'])

    @staticmethod
    def location_unavailable(exc):
        return isinstance(exc, OSError) or exc.code in (
            'UNSAFE_ROOT', 'SETUP_REQUIRED', 'PROJECT_LOCATION_UNSUPPORTED',
            'PROJECT_LOCATION_SETUP_REQUIRED', 'PROTECTED_PROJECT_LOCATION',
            'PROJECT_LOCATION_CHANGED', 'PROTECTED_PROJECT', 'SCAN_SCOPE_DENIED')

    def reset_navigation(self):
        self.implementation_pending.clear()
        self.implementation_completed.clear()
        self.completion_pending.clear()
        self.completion_completed.clear()
        self.implementation_round = None
        self.design_pending.clear()
        self.design_completed.clear()
        self.plan_pending.clear()
        self.plan_completed.clear()
        self.decision_pending.clear()
        self.decision_completed.clear()
        self.revision_preview = None

    def view(self):
        # An internal view belongs to its calling native action. A standalone
        # UI refresh owns a read scope and cannot acquire a write effect.
        if ds._effect.get() is not None:return self._view()
        with ds.operation_effect('view',write=False,role='operator'):
            from kmad_core.project_diagnostics import finalize
            return finalize(self._view(),'view')

    def _view(self):
        before = self.authorization_stamp()
        listed = self.session.execute('list', {})
        result = dict(listed)
        result['sharingNotice'] = self.sharing_notice
        if listed.get('workData') is not None:
            state,_=self.session.load()
            result.update(documentPath=state['documentPath'],dataPath=str(state['documentPath'])+'.data',selection=listed['expected'],authorization=before,progressCurrent=bool(listed.get('ok') and before==self.authorization_stamp() and state['routingEpoch']==listed['expected']['routingEpoch']))
            return result
        s, _ = self.session.load()
        result['documentPath'] = s['documentPath']
        result['dataPath'] = str(s['documentPath']) + '.data' if s['documentPath'] else None
        result['selection'] = dict(sessionId=s['sessionId'],routingEpoch=s['routingEpoch'])
        if s['documentPath']:
            with locked(self.session.lockpath):
                current, _ = self.session.load(); d = self.session.document(current)
                with d._locked():
                    d._load(); self.session.check(current,d)
                    result['selection'] = self.session.expected(current,d)
        if listed['expected']:
            result['selection'] = listed['expected']
            if listed['mode'] == 'adopted':
                result.update(self.session.execute('cognition', dict(expected=listed['expected'])))
                design = self.session.execute('design_read', dict(expected=listed['expected']))
                if design['ok']: result['designData'] = design['designData']
                else: result['designError'] = design.get('error')
                plan = self.session.execute('plan_read', dict(expected=listed['expected']))
                if plan['ok']: result['executionData'] = plan['executionData']
                else: result['executionError'] = plan.get('error')
                design_data=result.get('designData',{})
                fixed_ref=result.get('executionData',{}).get('fixedRef')
                facts=design_data.get('progress',{})
                bindings=facts.get('roundBindings',[])
                result['progressHistory']=dict(rounds=copy.deepcopy(bindings),design=copy.deepcopy(facts))
                if any(row['availability']!='available' for row in bindings):
                    result['implementationError']=dict(code='ROUND_BINDING_UNAVAILABLE')
                available = [row['roundId'] for row in bindings if row['availability']=='available'
                    and row['fixedPlanRef']==fixed_ref and row['approvedDesignRef']==design_data.get('approvedRef')
                    and design_data.get('approvedCurrent') is True and result.get('executionData',{}).get('fixedCurrent') is True]
                submission=facts.get('submission')
                if submission and submission.get('fixedPlanRef')!=fixed_ref:
                    design_data['progress']=dict(facts,submission=None,evaluation=None,evaluationCount=0,approval=None)
                    design_data.update(proposalRef=None,clearance=False,approvedCurrent=False)
                rid = self.implementation_round
                if rid not in available: rid = available[0] if len(available)==1 else None
                self.implementation_round=rid
                if rid:
                    implementation = self.session.execute('implementation_read',dict(expected=listed['expected'],roundId=rid))
                    if implementation['ok']:
                        result['implementationData']=implementation['implementationData']
                        result['implementationData']['rounds']=available
                    else:result['implementationError']=implementation.get('error')
                    completion = self.session.execute('completion_read',dict(expected=listed['expected'],roundId=rid))
                    if completion['ok']:result['completionData']=completion['completionData']
                    else:result['completionError']=completion.get('error')
                else:
                    result['implementationData']=dict(rounds=available,roundId=None,ready=False,approvedCurrent=False,
                        nextAction='Select an existing bound round' if available else 'author: bind approved Design round')
            else:
                result.update(self.session.execute('read', dict(expected=listed['expected'],snapshot='working')))
        after = self.authorization_stamp()
        if listed.get('expected') is not None:
            try:
                latest=self.currentness_check(dict(expected=listed['expected']))
                if latest['expected']!=listed['expected']:
                    result['progressError']=dict(code='STALE')
            except (ds.DraftError,OSError,ValueError,KeyError,TypeError):
                result['progressError']=dict(code='PROJECT_UNAVAILABLE')
        result['authorization'] = after
        result['progressCurrent'] = bool(result.get('ok') and before == after and
            not result.get('progressError') and not result.get('designError') and not result.get('executionError') and not result.get('implementationError') and not result.get('completionError'))
        if before != after:
            result['progressError'] = dict(code='AUTHORIZATION_STALE')
        if not result['progressCurrent']:
            for key in ('designData', 'executionData'):
                if key in result:
                    result[key]['clearance'] = False
                    result[key]['approvedCurrent' if key == 'designData' else 'fixedCurrent'] = False
            if 'completionData' in result:
                result['completionData'].update(ready=False,completedCurrent=False)
            if 'implementationData' in result:
                result['implementationData'].update(ready=False,current=False,approvedCurrent=False)
        result['currentProgress']=current_progress(result)
        from kmad_core.project_scan_view import compact
        return compact(result)

    def authorization_stamp(self):
        with self.registry.lock():
            value, _ = self.registry.load()
            return dict(installationId=value['installationId'] if value else None,
                        revision=value['revision'] if value else 0)

    def currentness_check(self, args):
        from kmad_core.project_protocol import validate
        ds.exact(args, ('expected',))
        validate('work_read', args)
        with self.registry.lock(), locked(self.session.lockpath):
            value, _ = self.registry.load()
            s, _ = self.session.load()
            d = self.session.document(s)
            with d._locked():
                d._load(); self.session.check(s, d)
                expected = self.session.expected(s, d)
                ds.need(all(args['expected'][k] == expected[k] for k in
                    ('sessionId', 'routingEpoch', 'documentId', 'workspaceId', 'projectId')), 'ROUTE_STALE')
                return dict(ok=True, mode=adoption.inspect(d), expected=expected,
                    authorization=dict(installationId=value['installationId'] if value else None,
                                       revision=value['revision'] if value else 0))

    def action(self, op, args):
        writes={'outcome-lifecycle-confirm','work-confirm','adopt','recover','revision-adopt','decision-confirm','plan-confirm','design-confirm',
                'implementation-confirm','completion-confirm','sharing-import'}
        reads={'progress-history','progress-detail','plan-preview','design-preview','implementation-preview',
               'completion-preview','revision-preview','decision-preview'}
        if op not in writes|reads:return self._action(op,args)
        with ds.operation_effect(op,write=op in writes,role='operator') as effect:
            try:
                result=self._action(op,args)
                from kmad_core.project_diagnostics import finalize
                return finalize(result, op)
            except ds.DraftError as exc:
                if effect.write:exc.metadata['effect']=effect.snapshot()
                exc.metadata['diagnosticContext']=dict(traceId=effect.trace_id,operation=op)
                raise
            except (OSError,ValueError,TypeError,KeyError) as exc:
                ds.effect_started()
                raise ds.DraftError('HOST_OPERATION_FAILED',**({'effect':effect.snapshot()} if effect.write else {}),
                    diagnosticContext=dict(traceId=effect.trace_id,operation=op)) from exc

    def _action(self, op, args):
        preview = getattr(self.session.runtime_paths, 'preview', None)
        if preview:
            from kmad_core.project_document import effect_guard
            from kmad_core.project_preview import native_may_change_project
            if native_may_change_project(self, op, args):
                preview.require_active()
                with effect_guard(preview.require_active):
                    return self._dispatch(op, args)
        return self._dispatch(op, args)

    def _dispatch(self, op, args):
        paths = self.session.runtime_paths
        preview = getattr(paths, 'preview', None)
        if op == 'preview-status' and preview:
            ds.exact(args, ())
            return dict(ok=True, **preview.status())
        if op == 'preview-git' and preview:
            ds.exact(args, ('path',))
            return preview.choose_git(paths, args['path'])
        if op == 'preview-export' and preview:
            ds.exact(args, ('destination', 'expected'))
            from kmad_core.project_preview_export import export_project
            return export_project(self.session, args['destination'], args['expected'])
        if op == 'preview-recovery' and preview:
            ds.exact(args, ('expected', 'subjectRef', 'checks'))
            from kmad_core.project_preview_export import preserve_review_checks
            return preserve_review_checks(self.session, args['expected'], args['subjectRef'], args['checks'])
        if op in ('work-preview','work-confirm','work-read','work-list','outcome-lifecycle-preview','outcome-lifecycle-confirm'):
            from kmad_core.project_work_native import action
            return action(self,op,args)
        if op in ('plan-confirm','design-confirm','implementation-confirm','completion-confirm','revision-adopt','decision-confirm','plan-preview','design-preview','implementation-preview','completion-preview','revision-preview','decision-preview'):
            raise ds.DraftError('CONTRACT_UPGRADE_REQUIRED','Use the current common subject native decision.')
        if op in ('tunnel-settings', 'tunnel-save', 'tunnel-start', 'tunnel-stop', 'tunnel-delete', 'tunnel-shutdown', 'tunnel-autostart'):
            ds.need(self.tunnel is not None, 'TUNNEL_SETUP_REQUIRED')
            if self.manual_remote and op in ('tunnel-save', 'tunnel-autostart'):
                key = 'autoStart' if op == 'tunnel-save' else 'enabled'
                ds.need(isinstance(args, dict) and key in args and type(args[key]) is bool, 'INVALID_INPUT')
                ds.need(not args[key], 'REMOTE_MANUAL_ONLY')
            if op == 'tunnel-save': return self.tunnel.save(args)
            if op == 'tunnel-autostart': return self.tunnel.set_autostart(args)
            if op == 'tunnel-delete':
                ds.exact(args, ('revision',))
                return self.tunnel.stop(delete_revision=args['revision'])
            ds.exact(args, ())
            if op == 'tunnel-start': return self.tunnel.start()
            if op in ('tunnel-stop', 'tunnel-shutdown'):
                return self.tunnel.stop(closing=op == 'tunnel-shutdown')
            return self.tunnel.status()
        if op in ('provider-code-copy', 'muse-instruction-copy'):
            if op == 'provider-code-copy' and set(args) != {'participantId'}:
                ds.exact(args, ('participantId', 'expectedAuthorizationRevision', 'expectedCredentialRevision'))
                ds.uid(args['participantId'])
                for key in ('expectedAuthorizationRevision', 'expectedCredentialRevision'):
                    ds.integer(args[key], 1)
                return self.registry.copy_provider_code(args['participantId'],
                    expected_authorization=args['expectedAuthorizationRevision'],
                    expected_credential=args['expectedCredentialRevision'])
            ds.exact(args, ('participantId',)); ds.uid(args['participantId'])
            if op == 'provider-code-copy': return self.registry.copy_provider_code(args['participantId'])
            from kmad_core.project_clipboard import copy_text
            copy_text(self.registry.muse_instruction(args['participantId']))
            return dict(ok=True, copied=True)
        if op in ('remote-settings', 'remote-binding-save', 'remote-start', 'remote-stop',
                  'remote-autostart-set', 'remote-binding-remove', 'remote-serve-inspect'):
            if self.remote_endpoint is None:
                from kmad_core.project_remote_native import NativeRemote
                from kmad_core.project_runtime_paths import RuntimePaths
                self.remote_endpoint = NativeRemote(self.session.path, self.session.runtime_paths or RuntimePaths.production())
            guard_pair = ('expectedRegistryRevision', 'expectedRuntimeRevision')
            def pair(base):
                extra = guard_pair if any(k in args for k in guard_pair) else ()
                ds.exact(args, (*base, *extra))
                for k in extra: ds.integer(args[k], 0)
                return tuple(args.get(k) for k in guard_pair)
            if op == 'remote-binding-save':
                g = pair(('participantId', 'hostname', 'header', 'expectedRevision')); ds.uid(args['participantId'])
                return self.remote_endpoint.save(args['participantId'], args['hostname'], args['header'], args['expectedRevision'], *g)
            if op == 'remote-autostart-set':
                if 'restoreState' in args:
                    ds.exact(args, ('expectedRevision', *guard_pair, 'restoreState'))
                    for k in ('expectedRevision', *guard_pair): ds.integer(args[k], 0)
                    ds.need(not self.manual_remote or args['restoreState'] is False, 'REMOTE_MANUAL_ONLY')
                    return self.remote_endpoint.set_restore(args['expectedRevision'], args['expectedRegistryRevision'],
                                                            args['expectedRuntimeRevision'], args['restoreState'])
                ds.exact(args, ('expectedRevision', 'enabled'))
                ds.need(not self.manual_remote or args['enabled'] is False, 'REMOTE_MANUAL_ONLY')
                return self.remote_endpoint.set_autostart(args['expectedRevision'], args['enabled'])
            if op == 'remote-binding-remove':
                if 'retiredParticipantId' in args:
                    ds.exact(args, ('expectedRevision', 'bindingId', 'retiredParticipantId', *guard_pair))
                    ds.uid(args['retiredParticipantId'])
                    for key in guard_pair:
                        ds.integer(args[key], 0)
                    return self.remote_endpoint.remove(args['bindingId'], args['expectedRevision'],
                        *(args[key] for key in guard_pair), retired_participant=args['retiredParticipantId'])
                g = pair(('expectedRevision', 'bindingId'))
                return self.remote_endpoint.remove(args['bindingId'], args['expectedRevision'], *g)
            if op == 'remote-serve-inspect':
                ds.exact(args, ('bindingId',)); ds.uid(args['bindingId'])
                from kmad_core.project_serve_inspect import inspect
                settings = self.remote_endpoint.snapshot()
                ds.need(settings.get('settingsAvailable') is not False, 'REMOTE_SETTINGS_UNAVAILABLE')
                binding = next((b for b in settings['bindings'] if b['bindingId'] == args['bindingId']), None)
                ds.need(binding is not None, 'UNKNOWN_BINDING')
                return inspect(binding)
            if op in ('remote-start', 'remote-stop'):
                preserve = 'preserveIntent' in args
                if preserve: ds.need(args['preserveIntent'] is True, 'INVALID_INPUT')
                keys = ('expectedRemoteRevision', *guard_pair) if any(k != 'preserveIntent' for k in args) else ()
                ds.exact(args, (*keys, *(('preserveIntent',) if preserve else ())))
                ds.need(not (op == 'remote-start' and preserve and not keys), 'INVALID_INPUT')
                for k in keys: ds.integer(args[k], 0)
                g = tuple(args[k] for k in keys)
                # A manual test must not change a pre-existing restart preference.
                preserve = preserve or self.manual_remote
                return (self.remote_endpoint.start(*g, preserve_intent=preserve) if op == 'remote-start'
                        else self.remote_endpoint.stop(*g, preserve_intent=preserve))
            ds.exact(args, ())
            return self.remote_endpoint.snapshot()
        if op == 'project-folder':
            ds.exact(args, ('path',))
            return dict(ok=True, path=str(location.check_folder(self.session.runtime_paths, args['path'])))
        if op == 'navigation-state':
            ds.exact(args, ())
            with locked(self.session.lockpath):
                s, _ = self.session._load_state()
                ds.need(process_start(self.owner) == self.owner_start, 'SESSION_OWNER_GONE')
                if not s['documentPath']:
                    return dict(ok=True, mode='none', documentPath=None, expected=None,
                                selection=dict(sessionId=s['sessionId'], routingEpoch=s['routingEpoch']), dirty=False)
                try:
                    d = self.session.document(s)
                    d._load()
                    self.session.check(s, d)
                except (OSError, ds.DraftError) as exc:
                    if not self.location_unavailable(exc):
                        raise
                    return dict(ok=True, mode='blocked', documentPath=s['documentPath'], expected=None,
                                selection=self.recovery_selection(s), dirty=None, detachRequired=True,
                                error=dict(code='PROJECT_LOCATION_LOST'))
                with d._locked():
                    d._load(); self.session.check(s, d)
                    expected = self.session.expected(s, d)
                    project = ds.listing(d.document['workspace'])['projects'][0]
                    if d.document['adoptionRef'] is not None and not d.data.exists():
                        ds.need(d.document['adoptionRef']['instanceId'] == 'project-'+d.document['documentId'], 'IDENTITY_MISMATCH')
                        mode = 'blocked'
                    else:
                        try:
                            mode = adoption.inspect(d)
                        except ds.DraftError:
                            mode = 'blocked'
                    return dict(ok=True, mode=mode, documentPath=s['documentPath'],
                                expected=expected, selection=expected, projectName=project['name'],
                                dirty=False if mode == 'adopted' else project['dirty'])
        if op == 'implementation-round':
            ds.exact(args,('expected','roundId')); ds.uid(args['roundId'])
            current=self.view()
            ds.need(current.get('progressCurrent') and args['expected']==current.get('expected') and
                    args['roundId'] in current.get('implementationData',{}).get('rounds',[]),'ROUTE_STALE')
            result=self.session.execute('implementation_read',args)
            ds.need(result.get('ok') and args['roundId'] in result['implementationData']['rounds'],'ROUTE_STALE')
            self.implementation_round=args['roundId'];self.implementation_pending.clear()
            return result
        if op == 'currentness-check':
            return self.currentness_check(args)
        if op in ('progress-history', 'progress-detail'):
            fields0 = ('expected', 'authorization', 'stage', 'cursor') if op == 'progress-history' else ('expected', 'authorization', 'stage', 'reference', 'readPage')
            ds.exact(args,fields0+(('roundId',) if args.get('stage') in ('implementation','completion') else ()))
            ds.need(args['stage'] in ('plan', 'design','implementation','completion'), 'INVALID_INPUT')
            ds.exact(args['authorization'], ('installationId', 'revision'))
            before = self.authorization_stamp()
            ds.need(before == args['authorization'], 'AUTHORIZATION_STALE')
            fields = ('expected', 'cursor') if op == 'progress-history' else ('expected', 'reference', 'readPage')
            payload={key:args[key] for key in fields}
            if args['stage'] in ('implementation','completion'): payload['roundId']=args['roundId']
            result = self.session.execute(args['stage'] + ('_history' if op == 'progress-history' else '_resolve'),payload)
            ds.need(before == self.authorization_stamp(), 'AUTHORIZATION_STALE')
            return result
        if op in ('evidence-history','evidence-page'):
            # Read-only native route, bound to the displayed Project expected value.
            # Always force existing paged resolve; never expose a generic operation.
            if op=='evidence-history':
                ds.exact(args,('expected','cursor'))
                return self.session.execute('plan_history',args)
            ds.exact(args,('expected','reference','readPage'))
            ds.need(type(args['reference']) is dict and args['reference'].get('kind')=='observation','INVALID_INPUT')
            ds.need(type(args['readPage']) is dict,'INVALID_INPUT')
            return self.session.execute('plan_resolve',args)
        if op.startswith('connection-setup-'):
            # Retired writes are denied before Registry/adapter access, including
            # the former before-only metadata rename. No legacy state is changed.
            if op in ('connection-setup-preview','connection-setup-apply','connection-setup-restore','connection-setup-delete-backup','connection-setup-abandon'):
                raise ds.DraftError('SETTINGS_SAFETY_HOLD','Legacy client settings changes are retired. Existing settings and recovery evidence are retained.')
            ds.need(op in ('connection-setup-inspect','connection-setup-recovery'), 'INVALID_INPUT')
            from kmad_core.project_client_settings import ClientSettings
            if self.client_settings is None:
                snapshot=self.registry.public()
                ds.need(snapshot['installationId'] is not None,'UNREGISTERED')
                self.client_settings=ClientSettings(self.client_settings_session,snapshot['installationId'])
            adapter=self.client_settings
            if op=='connection-setup-inspect':
                ds.exact(args,());return adapter.inspect_existing()
            if op=='connection-setup-recovery':
                # Private diagnostic only: paths/hashes/preview must not be
                # projected to renderers, guides, clipboard or normal logs.
                # The remaining volatile preview grants no mutation authority.
                ds.exact(args,());return adapter.classify_recovery()
            raise ds.DraftError('INVALID_INPUT')
        if op == 'connection-status':
            ds.exact(args,())
            from kmad_core.project_connection import status
            result=status(self.session.path, self.session.runtime_paths)
            result['configuration']='登録範囲はAI接続手順に沿ってclient側で確認してください。登録の申告だけでは接続成功になりません。'
            return result
        if op == 'role-instruction-copy':
            from kmad_core.project_clipboard import copy_text
            if set(args) == {'participantId'}:
                ds.uid(args['participantId'])
                copy_text(self.registry.role_instruction(args['participantId']))
                return dict(ok=True,copied=True)
            ds.exact(args,('participantId','expectedAuthorizationRevision','transport','expectedContentDigest'))
            ds.uid(args['participantId']); ds.integer(args['expectedAuthorizationRevision'],1)
            ds.need(args['transport'] in ('local','tunnel'),'INVALID_INPUT')
            from kmad_core.project_connection_guide import payload as read_connection_guide
            guide=read_connection_guide(dict(section=args['transport'],expectedContentDigest=args['expectedContentDigest']))
            if not guide.get('ok'):
                english=read_connection_guide(dict(section='en/'+args['transport'],expectedContentDigest=args['expectedContentDigest']))
                if english.get('ok'):
                    guide=english
            ds.need(guide.get('ok'),guide.get('error',{}).get('code','CONNECTION_GUIDE_UNAVAILABLE'))
            p=self.registry.public()['participants'].get(args['participantId'])
            ds.need(p and p['status']=='active' and p['authorizationRevision']==args['expectedAuthorizationRevision'],'AUTH_STALE')
            from kmad_core.project_instance import server_name
            launch=dict(transport='stdio',serverName=server_name(self.binding),command=sys.executable,
                args=['-I', *(['-B'] if preview else []), str(Path(__file__).with_name('project_bridge.py')),
                      '--project-session',str(self.session.path)])
            if args['transport']=='tunnel':
                ds.need(p['credentialMode']=='code','PROFILE_REQUIRES_EXPLICIT_ROTATE')
                launch['args'].append('--remote-o1-o9')
            if p['credentialMode']=='profile':
                launch['args'] += ['--participant-profile',p['selector'],'--expected-role',p['role']]
                instruction='Use this existing profile. Verify role, Project and Outcome with kmad_connection_check.'
            else:
                instruction=self.registry.role_instruction(args['participantId'])
            if self.binding and args['transport'] == 'local':
                instruction += '\nStart the selected Core and open its Project before connecting. '
                if p['credentialMode']=='code':
                    instruction += ('After a Core restart, use kmad_connection_check and a fresh list to verify '
                                    'installationId, hostSessionId, role and Project before work. If the check itself '
                                    'returns ROUTE_STALE on an older bridge, disconnect and reconnect this MCP server.')
                else:
                    instruction += 'After a Core restart, reconnect the existing profile and verify the Project and role.'
                instruction += ' Do not replay pending writes.'
            text=ds.encode(launch).decode()+'\n'+instruction+'\n'+guide['text']+'\nsection: '+guide['sectionId']+'\ncontentDigest: '+guide['contentDigest']
            text+='\n'+'\n'.join(child['title']+' ['+child['id']+']：'+child['summary'] for child in guide['children'])
            verification_section='en/verification' if guide['sectionId'].startswith('en/') else 'verification'
            verification=read_connection_guide(dict(section=verification_section,expectedContentDigest=guide['contentDigest']))
            ds.need(verification.get('ok'),verification.get('error',{}).get('code','CONNECTION_GUIDE_UNAVAILABLE'))
            text+='\n'+verification['text']+'\nsection: '+verification_section+'\ncontentDigest: '+guide['contentDigest']
            ds.need(self.registry.public()['participants'].get(args['participantId'])==p,'AUTH_STALE')
            copy_text(text)
            return dict(ok=True,copied=True)
        if op == 'participants':
            ds.exact(args,()); return dict(ok=True,**self.registry.public())
        if op == 'participants-status':
            ds.exact(args,('operationId',));ds.uid(args['operationId'])
            with self.registry.lock():
                auth,_=self.registry.load();record=auth['operations'].get(args['operationId']) if auth else None
                return dict(ok=True,effect=record['result'] if record else None)
        if op == 'participants-preview':
            import uuid
            from kmad_core.plan_governance import digest
            ds.exact(args,('expectedRevision','changes'))
            snapshot=self.registry.public()
            ds.need(args['expectedRevision']==snapshot['revision'],'AUTH_STALE')
            ds.need(type(args['changes']) is list and 0<len(args['changes'])<=20)
            for change in args['changes']:
                ds.exact(change,('action','participantId','expectedAuthorizationRevision','name','role','connection','nonContribution','sourceRefs','replaces'))
                ds.need(change['action'] in ('enroll','rename','rotate','reassign','revoke'))
                ds.need(change['role'] in ('strategy','author','reviewer'))
                for k in ('name','connection','nonContribution'):ds.text(change[k],empty=(k=='nonContribution'))
                ds.need(type(change['sourceRefs']) is list)
                for source in change['sourceRefs']:ds.text(source)
                previous=snapshot['participants'].get(change['participantId'])
                ds.need((previous is None and change['participantId'] is None and change['action']=='enroll' and change['expectedAuthorizationRevision']==0) or
                        (previous is not None and previous['authorizationRevision']==change['expectedAuthorizationRevision']),'AUTH_STALE')
            p=dict(args,operationId=str(uuid.uuid4()))
            p['previewDigest']=digest(p);self.participant_pending=copy.deepcopy(p)
            return dict(ok=True,preview=p)
        if op in ('participants-confirm','participants-abort'):
            ds.exact(args,('operationId','previewDigest'))
            p=self.participant_pending
            ds.need(p and p['operationId']==args['operationId'] and p['previewDigest']==args['previewDigest'],'REVIEW_STALE')
            if op=='participants-abort':self.participant_pending=None;return dict(ok=True)
            result=self.registry.manage(p['expectedRevision'],p['operationId'],p['changes'],code_mode=True)
            self.participant_pending=None
            return dict(ok=True,**result)
        if op in ('target-root-preview','target-root-confirm','target-root-abort'):
            from kmad_core.project_target_binding import native
            return native(self,op,args)
        if op == 'view':
            ds.exact(args, ()); return self.view()
        if op == 'save':
            ds.exact(args, ('expected',))
            return self.session.execute('save', args)
        if op in ('implementation-preview','implementation-confirm','implementation-abort','implementation-status'):
            from kmad_core import project_implementation as implementation
            fields={'implementation-preview':('expected','roundId','claimRef','evaluationRef','previewDigest'),
                    'implementation-confirm':('operationId','previewDigest','operatorConfirmed'),
                    'implementation-abort':('operationId',),'implementation-status':('operationId','identity')}
            ds.exact(args,fields[op])
            with self.registry.lock(),locked(self.session.lockpath):
                s,_=self.session.load();d=self.session.document(s)
                with d._locked():
                    d._load();self.session.check(s,d);e=self.session.expected(s,d)
                    ds.need(process_start(self.owner)==self.owner_start,'SESSION_OWNER_GONE')
                    if op=='implementation-abort':
                        self.implementation_pending.pop(args['operationId'],None);return dict(ok=True)
                    if op=='implementation-status':
                        ds.need(args['identity']==implementation.identity(d),'ROUTE_STALE')
                        return dict(ok=True,effect=implementation.state(d)['operations'].get(args['operationId']))
                    if op=='implementation-preview':
                        ds.need(args['expected']==e and args['claimRef']==implementation.state(d)['heads'].get(args['roundId']),'STALE')
                        p=implementation.preview(d,e,self.registry,args['roundId'],cache={})
                        ds.need(p['evaluationRef']==args['evaluationRef'] and p['previewDigest']==args['previewDigest'],'NATIVE_PREVIEW_STALE')
                        self.implementation_pending.clear();self.implementation_pending[p['operationId']]=p
                        return dict(ok=True,preview=p)
                    p=self.implementation_pending.get(args['operationId']) or self.implementation_completed.get(args['operationId'])
                    ds.need(p and p['previewDigest']==args['previewDigest'],'REVIEW_STALE')
                    result=implementation.confirm(d,e,self.registry,p,args['operatorConfirmed'],cache={})
                    self.implementation_completed[p['operationId']]=p;self.implementation_pending.pop(p['operationId'],None)
                    return dict(ok=True,**result)
        if op in ('completion-preview','completion-confirm','completion-abort','completion-status'):
            from kmad_core import project_completion as completion
            fields={'completion-preview':('expected','roundId','bcheckRef','evaluationRef','previewDigest'),
                    'completion-confirm':('operationId','previewDigest','operatorConfirmed'),
                    'completion-abort':('operationId',),'completion-status':('operationId','identity')}
            ds.exact(args,fields[op])
            with self.registry.lock(),locked(self.session.lockpath):
                s,_=self.session.load();d=self.session.document(s)
                with d._locked():
                    d._load();self.session.check(s,d);e=self.session.expected(s,d)
                    ds.need(process_start(self.owner)==self.owner_start,'SESSION_OWNER_GONE')
                    if op=='completion-abort':
                        self.completion_pending.pop(args['operationId'],None);return dict(ok=True)
                    if op=='completion-status':
                        ds.need(args['identity']==completion.identity(d),'ROUTE_STALE')
                        return dict(ok=True,effect=completion.state(d)['operations'].get(args['operationId']))
                    if op=='completion-preview':
                        ds.need(args['expected']==e and args['bcheckRef']==completion.state(d)['heads'].get(args['roundId']),'STALE')
                        p=completion.preview(d,e,self.registry,args['roundId'],cache={})
                        ds.need(p['evaluationRef']==args['evaluationRef'] and p['previewDigest']==args['previewDigest'],'NATIVE_PREVIEW_STALE')
                        self.completion_pending.clear();self.completion_pending[p['operationId']]=p
                        return dict(ok=True,preview=p)
                    p=self.completion_pending.get(args['operationId']) or self.completion_completed.get(args['operationId'])
                    ds.need(p and p['previewDigest']==args['previewDigest'],'REVIEW_STALE')
                    result=completion.confirm(d,e,self.registry,p,args['operatorConfirmed'],cache={})
                    self.completion_completed[p['operationId']]=p;self.completion_pending.pop(p['operationId'],None)
                    return dict(ok=True,**result)
        if op in ('plan-preview','plan-confirm','plan-abort','plan-status',
                  'design-preview','design-confirm','design-abort','design-status'):
            from kmad_core import project_execution as execution
            is_design = op.startswith('design-')
            if is_design:
                from kmad_core import project_design as execution
                op = op.replace('design-', 'plan-', 1)
            pending = self.design_pending if is_design else self.plan_pending
            completed = self.design_completed if is_design else self.plan_completed
            fields={'plan-preview':('expected','proposalRef'), 'plan-confirm':('operationId','previewDigest'),
                    'plan-abort':('operationId',), 'plan-status':('operationId','identity')}
            ds.exact(args,fields[op])
            with self.registry.lock():
                with locked(self.session.lockpath):
                    s,_=self.session.load(); d=self.session.document(s)
                    with d._locked():
                        d._load(); self.session.check(s,d); e=self.session.expected(s,d)
                        ds.need(process_start(self.owner)==self.owner_start,'SESSION_OWNER_GONE')
                        if op=='plan-abort':
                            pending.pop(args['operationId'],None); return dict(ok=True)
                        if op=='plan-status':
                            ds.need(args['identity']==execution.identity(d),'ROUTE_STALE')
                            effect=execution.state(d)['operations'].get(args['operationId'])
                            return dict(ok=True,effect=effect)
                        if op=='plan-preview':
                            ds.need(args['expected']==e and args['proposalRef']==execution.state(d)['headRef'],'STALE')
                            p=execution.preview(d,e,self.registry,cache={})
                            pending.clear(); pending[p['operationId']] = p
                            return dict(ok=True,preview=p)
                        p=pending.get(args['operationId']) or completed.get(args['operationId'])
                        ds.need(p is not None and p['previewDigest']==args['previewDigest'],'REVIEW_STALE')
                        result=execution.confirm(d,e,self.registry,p,cache={})
                        completed[p['operationId']]=p
                        pending.pop(p['operationId'],None)
                        return dict(ok=True,**result)
        if op == 'import-preview':
            ds.exact(args, ('path',))
            self.session.check_location(args['path'], source=True)
            p = safe_path(args['path']); ds.need(p.name == 'workspace.json')
            store = ds.DraftStore(p.parent)
            with store._locked():
                w, raw = store._load(); ds.need(w is not None, 'NOT_FOUND')
                self.import_snapshot = (p, raw, copy.deepcopy(w))
            return dict(ok=True, projects=ds.listing(w)['projects'])
        if op in ('open','new','import','close'):
            fields = {'open':('path','selection'), 'new':('path','name','selection'),
                      'import':('path','projectId','selection'), 'close':('selection',)}
            detach = op == 'close' and 'detach' in args
            ds.exact(args, fields[op] + (('detach',) if detach else ()))
            if detach:
                ds.need(args['detach'] is True, 'INVALID_INPUT')
            with self.registry.lock(),locked(self.session.lockpath):
                s, raw = self.session._load_state()
                previous = self.recovery_selection(s)
                old_d = None
                d = None
                candidate = None
                if op != 'close':
                    path = Path(args['path'])
                    parent_identity = (self.session.check_location(args['path']) if op == 'open'
                                       else location.validate_new_destination(self.session.runtime_paths, args['path']))
                    d = ProjectDocument(path, writable=True)
                    d.runtime_paths = self.session.runtime_paths
                    d.project_parent_identity = parent_identity
                    if op == 'open':
                        with d.guard_place():
                            d._load(validate_target=False)
                            if d.document['adoptionRef'] is not None and not d.data.exists():
                                ds.need(args['path'] == s['documentPath'], 'CANONICAL_DATA_MISSING')
                                ds.need(args['selection'] == self.session.expected(s,d), 'STALE')
                                return dict(ok=True, transitioned=False, operation=op, mode='blocked',
                                            documentPath=s['documentPath'], selection=args['selection'],
                                            error=dict(code='CANONICAL_DATA_MISSING'))
                            ds.need(adoption.inspect_loaded(d, opening=True) != 'blocked', 'ADOPTION_INCOMPLETE_OR_MISSING')
                            candidate = d._loaded_raw
                if s['documentPath']:
                    try:
                        old_d = self.session.document(s)
                        old_d._load()
                        self.session.check(s,old_d)
                    except (OSError, ds.DraftError) as exc:
                        if not self.location_unavailable(exc):
                            raise
                        ds.need(detach, 'PROJECT_LOCATION_LOST')
                        old_d = None
                    if old_d is not None:
                        ds.need(not detach, 'STALE')
                        previous = self.session.expected(s,old_d)
                elif detach:
                    raise ds.DraftError('STALE')
                ds.need(args['selection'] == previous, 'STALE')
                if op == 'close':
                    self.sharing_notice=None
                    if old_d is not None:
                        with old_d._locked():
                            old_d._load(); self.session.check(s, old_d)
                            ds.need(self.session.expected(s, old_d) == previous, 'STALE')
                            s = self.session.select_locked(s, raw)
                    else:
                        s = self.session.select_locked(s, raw)
                    self.stop_runtime()
                    receipt = dict(documentPath=None, mode='none', error=None,
                                   selection=dict(sessionId=s['sessionId'], routingEpoch=s['routingEpoch']))
                else:
                    def confirm_destination():
                        ds.need(location.validate_new_destination(d.runtime_paths, d.path) == parent_identity,
                                'PROJECT_LOCATION_CHANGED')

                    if op == 'new':
                        confirm_destination()
                        d.create(args['name'], before_publish=confirm_destination)
                    if op == 'import':
                        ds.need(self.import_snapshot is not None, 'REVIEW_STALE')
                        source, source_raw, w = self.import_snapshot
                        p = next((p for p in w['projects'] if p['id'] == args['projectId']), None)
                        ds.need(p and p['saved'], 'NOT_SAVED')
                        project = dict(id=p['id'], working=copy.deepcopy(p['saved']), saved=copy.deepcopy(p['saved']))
                        origin = dict(kind='fur-b-workspace',workspaceId=w['workspaceId'],projectId=p['id'],
                            savedRevision=p['saved']['revision'],sourceSha256=hashlib.sha256(source_raw).hexdigest(),sourcePath=str(source))
                        def confirm_import():
                            confirm_destination()
                            ds.need(source.read_bytes() == source_raw, 'STALE')

                        confirm_destination()
                        d.create(p['saved']['content']['name'], project=project, origin=origin,
                                 before_publish=confirm_import)
                        self.import_snapshot = None
                    try:
                        with d._locked():
                            d._load()
                            if candidate is not None:
                                ds.need(self.session.check_location(d.path) == parent_identity, 'PROJECT_LOCATION_CHANGED')
                                ds.need(d._loaded_raw == candidate, 'STALE')
                            mode = adoption.inspect_loaded(d, opening=op == 'open')
                            ds.need(mode != 'blocked', 'ADOPTION_INCOMPLETE_OR_MISSING')
                            from kmad_core.project_target_binding import upgrade_location
                            if not preview:
                                upgrade_location(d)
                            elif preview.status()['active']:
                                from kmad_core.project_document import effect_guard
                                with effect_guard(preview.require_active):
                                    upgrade_location(d)
                            auth,_=self.registry.load()
                            sharing=None
                            if not preview and auth and d.document['schemaVersion']!=4:
                                from kmad_core.project_sharing import migrate_on_open
                                from kmad_core.project_runtime_paths import RuntimePaths
                                sharing=migrate_on_open(d,self.session.runtime_paths or RuntimePaths.production(),auth['installationId'])
                            self.sharing_notice=None
                            if op=='open' and sharing and sharing['state']=='unavailable':
                                self.sharing_notice='共有履歴を読み取れません。Projectは引き続き利用できます。担当AIに共有履歴の確認を依頼してください。'
                            elif op=='open' and sharing and sharing['state']=='import-required':
                                self.sharing_notice='旧共有履歴を自動取得できません。必要な履歴がある場合は、Projectメニューの「旧共有履歴を取り込む…」で旧Project別共有フォルダを選んでください。'
                            s = self.session.select_locked(s, raw, d, parent_identity=parent_identity)
                            self.stop_runtime()
                            error = dict(code='CANONICAL_DATA_MISSING') if mode == 'blocked' else None
                            try: self.runtime_locked(s, d)
                            except (ds.DraftError,OSError) as exc:
                                mode = 'blocked'
                                error = dict(code=exc.code if isinstance(exc, ds.DraftError) else 'READ_FAILED')
                            receipt = dict(documentPath=s['documentPath'], mode=mode, error=error,sharing=sharing,
                                           selection=self.session.expected(s, d))
                    except (OSError, ds.DraftError) as exc:
                        if op not in ('new', 'import'):
                            raise
                        return dict(ok=False, transitioned=False, createdProject=str(d.path),
                                    error=dict(code=exc.code if isinstance(exc, ds.DraftError)
                                               else 'PROJECT_SELECTION_FAILED'))
                self.reset_navigation()
            return dict(ok=True, transitioned=True, operation=op, **receipt)
        if op=='sharing-import':
            ds.exact(args,('expected','path'))
            with self.registry.lock(),locked(self.session.lockpath):
                s,_=self.session.load();d=self.session.document(s)
                with d._locked():
                    d._load();self.session.check(s,d);ds.need(self.session.expected(s,d)==args['expected'],'STALE')
                    ds.need(d.document['schemaVersion']!=4,'CONTRACT_UPGRADE_REQUIRED')
                    from kmad_core.project_sharing import import_history
                    self.session.check_location(args['path'], source=True)
                    result=import_history(d,args['path'])
                    self.sharing_notice=None
                    return dict(ok=True,sharing=result)
        if op in ('decision-preview','decision-confirm','decision-status','decision-abort'):
            from kmad_core import project_decisions as dec
            fields={'decision-preview':('kind','proposalRef','action','expected'),
                    'decision-confirm':('decisionId','previewDigest'),
                    'decision-status':('decisionId','identity'),'decision-abort':('decisionId',)}
            ds.exact(args,fields[op])
            with locked(self.session.lockpath):
                s,_=self.session.load();d=self.session.document(s)
                with d._locked():
                    d._load();self.session.check(s,d);e=self.session.expected(s,d)
                    ds.need(process_start(self.owner)==self.owner_start,'SESSION_OWNER_GONE')
                    if op=='decision-preview':
                        ds.need(args['expected']==e,'STALE')
                        p=dec.preview(d,e,args['kind'],args['proposalRef'],args['action'])
                        self.decision_pending={p['decisionId']:p}
                        return dict(ok=True,preview=p)
                    if op=='decision-status':return dict(ok=True,**dec.status(d,args['decisionId'],args['identity']))
                    if op=='decision-abort':
                        self.decision_pending.pop(args['decisionId'],None);return dict(ok=True)
                    p=self.decision_pending.get(args['decisionId'])
                    if p is None and args['decisionId'] in self.decision_completed:
                        done=self.decision_completed[args['decisionId']]
                        ds.need(args['previewDigest']==done['previewDigest'],'REVIEW_STALE')
                        status=dec.status(d,args['decisionId'],done['identity'])
                        ds.effect_committed()
                        return dict(ok=True,adopted=True,replayed=True,**status)
                    ds.need(p is not None and p['previewDigest']==args['previewDigest'],'REVIEW_STALE')
                    result=dec.confirm(d,e,p)
                    self.decision_completed[args['decisionId']]=dict(previewDigest=p['previewDigest'],identity=p['request']['identity'])
                    self.decision_pending.pop(args['decisionId'],None)
                    return dict(ok=True,**result)
        if op in ('revision-preview','revision-adopt'):
            from kmad_core import project_revision as rev
            ds.exact(args, () if op=='revision-preview' else ('expected','previewDigest'))
            with locked(self.session.lockpath):
                s,_=self.session.load();d=self.session.document(s)
                with d._locked():
                    d._load();self.session.check(s,d);e=self.session.expected(s,d)
                    if op=='revision-preview':
                        p=rev.preview(d,e);self.revision_preview=p
                        return dict(ok=True,preview=p)
                    p=getattr(self,'revision_preview',None)
                    ds.need(p is not None and args==dict(expected=p['expected'],previewDigest=p['previewDigest']),'REVIEW_STALE')
                    self.decision_pending.clear()
                    self.revision_preview=None
                    rev.adopt(d,e,p)
            return self.view()
        if op in ('preview','adopt'):
            ds.exact(args,() if op=='preview' else ('expected','review'))
            with self.registry.lock(),locked(self.session.lockpath):
                s,_=self.session.load();d=self.session.document(s)
                with d._locked():
                    d._load();self.session.check(s,d)
                    ds.need(d.document['schemaVersion']==4,'CONTRACT_UPGRADE_REQUIRED')
                    expected=self.session.expected(s,d)
                    if op=='preview':return dict(ok=True,expected=expected,review=adoption.preview(d))
                    ds.need(args['expected']==expected,'STALE')
                    adoption.adopt(d,args['review'])
                    return dict(ok=True,transitioned=True,mode='adopted',documentPath=str(d.path),selection=self.session.expected(s,d))
        if op=='recover':
            raise ds.DraftError('CONTRACT_UPGRADE_REQUIRED','Common initial adoption is atomic. Reopen the draft and confirm saved content to retry.')
        if op == 'recovery-preview':
            ds.exact(args, ())
            with locked(self.session.lockpath):
                s, _ = self.session.load(); d = self.session.document(s)
                with d._locked():
                    d._load(); self.session.check(s, d)
                    ds.need(d.document['adoptionRef'] and not (d.data/'state').exists(), 'RECOVERY_NOT_ALLOWED')
                    return dict(ok=True, expected=self.session.expected(s,d), document=copy.deepcopy(d.document))
        raise ds.DraftError('INVALID_INPUT')


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='strict')
    host = None
    startup_id = 0
    try:
        ds.need(len(sys.argv) == 1, 'PRIVATE_CHANNEL_REQUIRED')
        import msvcrt
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetFileType.argtypes = [wintypes.HANDLE]
        ds.need(kernel.GetFileType(msvcrt.get_osfhandle(3)) == 3, 'PRIVATE_CHANNEL_REQUIRED')
        channel = os.fdopen(3, 'rb', buffering=0)
        # Buffered line reader on the additional inherited pipe only, never stdin.
        import io
        channel = io.BufferedReader(channel)
        first = ds.decode(channel.readline(ds.WIRE_LIMIT+1))
        from kmad_core.project_runtime_paths import RuntimePaths, RuntimeMove, normalized
        paths = RuntimePaths.production()
        binding = paths.binding
        if binding:
            ds.exact(first, ('sessionPath', 'ownerPid', 'slot', 'instanceId'))
            ds.need(all(first[k] == binding[k] for k in ('slot', 'instanceId'))
                    and normalized(first['sessionPath']) == normalized(paths.user_data / 'project-session.json'),
                    'SETUP_REQUIRED')
        else:
            ds.exact(first, ('sessionPath','ownerPid'))
        ds.need(first['ownerPid'] in (os.getppid(),parent_pid(os.getppid())), 'PRIVATE_CHANNEL_REQUIRED')
        legacy = Path(first['sessionPath']).parent
        paths.native_context(legacy)
        # Both mutex handles live until this private host exits. The legacy
        # identity is retained so an old host from this checkout cannot overlap.
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.CreateMutexW.restype = wintypes.HANDLE
        owners = []
        identities = [str(Path(__file__).resolve().parent).lower()+'|'+str(paths.home).lower(),
                      'shared|'+str(paths.root).lower()]
        for identity in identities:
            h = kernel.CreateMutexW(None, True, 'Local\\KmadProject-'+hashlib.sha256(identity.encode()).hexdigest())
            ds.need(h and ctypes.get_last_error() != 183, 'PROJECT_WINDOW_IN_USE')
            owners.append(h)
        if binding:
            paths.validate(paths.session)
            preview = dict(required=False, destination=str(paths.root))
        else:
            move = RuntimeMove(paths, legacy, owner_pid=first['ownerPid'])
            preview = move.preview()
        print(ds.encode(dict(id=0,ok=True,runtimePreview=preview,sessionPath=str(paths.session))).decode(),flush=True)
        request = ds.decode(channel.readline(ds.WIRE_LIMIT+1))
        ds.exact(request, ('id','operation','arguments'))
        startup_id = request['id']
        ds.need(request['operation']=='runtime-start', 'PRIVATE_CHANNEL_REQUIRED')
        ds.exact(request['arguments'], ('acceptMigration',))
        ds.need(type(request['arguments']['acceptMigration']) is bool, 'INVALID_INPUT')
        reopen = None
        if binding:
            ds.need(not request['arguments']['acceptMigration'], 'SETUP_REQUIRED')
        elif preview['required']:
            ds.need(request['arguments']['acceptMigration'], 'RELOCATION_CANCELLED')
            # These folders belong only to the verified native source.
            (legacy/'auth').mkdir(parents=True,exist_ok=True)
            reopen = move.commit()
        elif not paths.root.exists(): move.create_empty()
        paths.validate(paths.session)
        with paths.guard():
            host = Host(paths.session,first['ownerPid'],paths if binding else None); host.start(owner_already_held=True)
            host.attach_remote(paths)
            host.client_settings_session = paths.session if binding else first['sessionPath']
            reopen_error = None
            if reopen:
                try:
                    with locked(host.session.lockpath): s,_ = host.session.load()
                    host.action('open',dict(path=reopen,selection=dict(sessionId=s['sessionId'],routingEpoch=s['routingEpoch'])))
                except (OSError,ValueError) as exc: reopen_error = getattr(exc,'code','PROJECT_REOPEN_FAILED')
        print(ds.encode(dict(id=request['id'],result=dict(ok=True,sessionPath=str(paths.session),reopenError=reopen_error))).decode(),flush=True)
        def watch_owner():
            while True:
                time.sleep(1)
                try: ds.need(process_start(host.owner) == host.owner_start, 'SESSION_OWNER_GONE')
                except (ValueError,OSError): os._exit(1)
        threading.Thread(target=watch_owner,daemon=True).start()
        while True:
            line = channel.readline(ds.WIRE_LIMIT+1)
            if not line: break
            request = ds.decode(line); ds.exact(request, ('id','operation','arguments'))
            try:
                paths.validate(host.session.path)
                with paths.guard():
                    result = host.action(request['operation'],request['arguments'])
            except ds.DraftError as exc: result = exc.payload()
            except (OSError,ValueError,TypeError,KeyError): result = ds.DraftError('HOST_OPERATION_FAILED').payload()
            print(ds.encode(dict(id=request['id'],result=result)).decode(),flush=True)
        return 0
    except (OSError,ValueError,TypeError,KeyError) as exc:
        error = dict(ok=False,error=dict(code=getattr(exc,'code','PRIVATE_CHANNEL_REQUIRED')))
        print(ds.encode(dict(id=startup_id, **error) if startup_id == 0 else dict(id=startup_id,result=error)).decode(),flush=True)
        return 2
    finally:
        if host:
            if host.tunnel: host.tunnel.close()
            if host.remote_endpoint: host.remote_endpoint.stop(preserve_intent=True)
            host.stop_runtime()


if __name__ == '__main__':
    raise SystemExit(main())
