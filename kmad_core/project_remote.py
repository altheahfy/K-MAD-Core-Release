"""Role-scoped Remote contract. Authority and storage remain in existing Core."""
import asyncio
import copy
import threading
import uuid
import re
import time
from dataclasses import dataclass, field

from . import draft_store as ds
from .draft_protocol import obj, GUIDE_OUTPUT
from .project_protocol import INPUTS, OUTPUT, EXPECTED
from .project_connection import input_schema, execute
from . import project_remote_contract as contract
from .project_remote_transfer import InputStore, ResultStore
from .project_remote_projection import REMOTE_VIEW, public_view, bounded_page, encoded_size, excludes_secret

PROFILE = contract.PROFILE
REQUEST_LIMIT = 32 * 1024 * 1024
RESPONSE_LIMIT = 8 * 1024 * 1024
DEADLINE = 30
OPERATIONS = contract.catalog()
from .project_participants import WRITES
STATIC = frozenset(contract.STATIC.values())
META = ('workspaceId', 'workspaceRevision', 'selectionEpoch', 'projectId',
        'workingRevision', 'savedRevision', 'dirty', 'contentDigest')
FIELDS = {
    'list': (*META, 'selectedProjectId', 'projects', 'metadataRole'),
    'read': (*META, 'content', 'snapshot', 'revision'),
    'propose': (*META, 'candidateDigest', 'summary'),
    'update': META, 'save': META,
    'cognition': ('cognition', 'presentation', 'decisionView', 'remoteProjection'),
    'connection_check': ('verifiedRole', 'participantId', 'installationId',
                         'authorizationRevision', 'credentialRevision', 'project',
                         'expected', 'checkedAt', 'hostSessionId', 'bridge',
                         'nextOperations', 'status','mode','currentStage'),
}
SAFE_CODES = frozenset('''INVALID_INPUT UNAUTHENTICATED UNREGISTERED CREDENTIAL_STALE
CONTEXT_MISMATCH ROLE_MISMATCH INVALID_ROLE_CODE ROLE_DENIED NO_PROJECT STALE
ROUTE_STALE REFRESH_REQUIRED NOT_SAVED NOT_ADOPTED ALREADY_ADOPTED
ADOPTED_USE_REVISION_READ ADOPTION_INCOMPLETE_OR_MISSING READ_ONLY
PROJECT_UNAVAILABLE RUNTIME_UNAVAILABLE RUNTIME_READ_FAILED SETUP_REQUIRED
UNSUPPORTED_LAUNCH_CONTEXT SIZE_LIMIT CANCELLED COMMIT_UNKNOWN PERSIST_FAILED
STORE_INVALID BUSY OPERATION_LOCK_BUSY OUTPUT_UNSUPPORTED SECRET_IN_OUTPUT
REMOTE_OPERATION_FAILED TIMEOUT AUTH_LOCK_REQUIRED ROLE_CONNECTION_REQUIRED
HANDOFF_BINDING_MISMATCH HANDOFF_CORRUPT HANDOFF_RECIPIENT_DENIED HANDOFF_TRANSITION_DENIED
HANDOFF_NOT_FOUND HANDOFF_EVENT_LIMIT OPERATION_CONFLICT'''.split())
SAFE_CODES |= frozenset('''SCAN_TOOL_BLOCKED CONTRACT_UPGRADE_REQUIRED COMMON_CONTENT_MISSING COMMON_CONTENT_CHANGED
REFERENCE_NOT_FOUND REFERENCE_MISMATCH REFERENCE_CYCLE BASIS_REQUIRED BASIS_REVISION_REQUIRED
WORK_EXISTS NATIVE_PREVIEW_STALE MIGRATION_SOURCE_CHANGED UNKNOWN_SOURCE_KEY ALREADY_APPROVED'''.split())


def failure(code, *, effect=None, operation=None):
    code = code if type(code) is str and re.fullmatch(r'[A-Z][A-Z0-9_]{0,79}', code) else 'REMOTE_OPERATION_FAILED'
    message = {
        'HANDOFF_BINDING_MISMATCH': 'この共有領域は原本Projectに結び付いています。原本をCoreで開いて続けてください。同じdocumentIdの複製では共有できません。',
        'BUSY': 'This request was not executed. Another conversation or earlier worker is active. Retry identical input at 250/500/1000ms, at most three times.',
        'OPERATION_LOCK_BUSY': 'Storage is busy. Stop; do not automatically retry.',
        'COMMIT_UNKNOWN': 'Write effect unknown. Do not retry. Read back once, then ask the Operator if unresolved.',
        'ADOPTED_USE_REVISION_READ': 'Draft read is unavailable after adoption. Use kmad_read_cognition.',
        'SETUP_REQUIRED': 'Check the local Core installation and Remote connection guide. Do not reissue credentials automatically.',
    }.get(code, 'Remote operation could not provide a complete result. Check the current Project and connection guide.')
    if code=='COMMIT_UNKNOWN' and effect=='committed':
        message='The owner confirmed the committed effect; the response is unavailable. Read the original operation before any further write.'
    elif code=='COMMIT_UNKNOWN' and effect=='not-executed':
        message='The owner confirmed that publication did not start; the response is unavailable. Inspect the same operation and input.'
    result = dict(ok=False, mode='blocked', expected=None, error=dict(code=code, message=message))
    if effect is not None:
        result['effect'] = dict(state=effect, operation=operation)
    return result


from .project_guide import PENDING, REMOTE_OPERATION_NOTICE, DESCRIPTION as GUIDE_DESCRIPTION



def remote_notice():
    from .project_connection_guide import summary
    return summary()+'\n'+REMOTE_OPERATION_NOTICE


def guide_payload(args=...):
    from .project_guide import payload, arguments
    args = arguments({} if args is ... else args)
    return payload(args)


def orientation_payload():
    from .orientation import TEXT
    return dict(ok=True, guideVersion=1, edition=PROFILE,
                source='orientation first-use guidance; common Remote contract',
                text=TEXT[:TEXT.index('現在のAはread-only')]+remote_notice())


def tool_input(op):
    return contract.tool_input(op)


EFFECT_SCHEMA = obj(dict(state=dict(enum=['committed', 'unknown', 'not-executed']),
                         operation=dict(type=['string', 'null'])))


def tool_output(op):
    if op == 'guide':
        from .project_guide import PROJECT_GUIDE_OUTPUT
        return PROJECT_GUIDE_OUTPUT
    if op == 'connection_guide':
        from .project_connection_guide import OUTPUT as CONNECTION_GUIDE_OUTPUT
        return CONNECTION_GUIDE_OUTPUT
    if op == 'orientation':
        return GUIDE_OUTPUT
    # Disjoint kind alternatives distinguish partial views/pending from a
    # successful business result; optional transport fields are not Core schema.
    common = copy.deepcopy(OUTPUT['properties'])
    common.update(effect=EFFECT_SCHEMA, remote=dict(type='object'), projection=dict(type='object'),
                  **{k: {} for k in FIELDS['connection_check']})
    common.update(receipt={}, callId={}, observedExpected={}, freshExpected={}, result={})
    normal = obj(common, ['ok'])
    variants = [normal]
    for kind in ('remote-page', 'remote-pending', 'remote-receipt', 'remote-input', 'remote-result'):
        variants.append(dict(type='object', properties=dict(kind=dict(const=kind), ok=dict(type='boolean')),
                             required=['kind', 'ok']))
    return dict(type='object', oneOf=variants)


def public_tool_output(op):
    from .project_plan_read import READABLE_OPERATIONS
    if op in READABLE_OPERATIONS:return None
    from .project_protocol import public_output
    result=tool_output(op) if op in STATIC else public_output(op, tool_output(op))
    if op not in STATIC:
        # The five existing transfer envelopes differ only in their kind const.
        # An enum is the exact same union, without five repeated declarations.
        ordinary,*transfer=result['anyOf']
        # Existing nullable primitive outputs have no other branch constraints.
        for field in ordinary['properties'].values():
            if 'anyOf' in field and all(set(v)=={'type'} for v in field['anyOf']):
                field['type']=[v['type'] for v in field.pop('anyOf')]
        combined=copy.deepcopy(transfer[0])
        combined['properties']['kind']={'enum':[v['properties']['kind']['const'] for v in transfer]}
        result['anyOf']=[ordinary,combined]
    return result


def committed_receipt(op, value):
    if op in WRITES and value.get('ok') is not True and value.get('effect')==dict(state='committed',operation=op):
        # Owner-confirmed effect survived a later read/display failure. This is a
        # transient recovery envelope, not a new canonical decision or receipt.
        from .project_diagnostics import preserve
        return preserve(value,dict(failure(value.get('error',{}).get('code','RESULT_UNAVAILABLE'),effect='committed',operation=op), kind='remote-receipt'))
    if (op not in WRITES or value.get('ok') is not True or not isinstance(value.get('expected'), dict)
            or value.get('effect') != dict(state='committed',operation=op)):
        return None
    refs = {}
    for key in ('revisionData', 'decisionData', 'executionData', 'designData', 'implementationData', 'completionData', 'handoffData', 'workData'):
        body = value.get(key, {})
        if type(body) is dict:
            if key=='workData':
                result=body.get('value',{})
                refs[key]=dict(operationId=body.get('operationId'),expected=body.get('expected'),value={k:v for k,v in result.items() if k.endswith(('Ref','Refs'))})
                continue
            refs[key] = {k: copy.deepcopy(v) for k, v in body.items()
                         if k in ('resultRef', 'resultRefs', 'replayed', 'planExpected', 'designExpected',
                                  'implementationExpected', 'completionExpected')}
    from .project_diagnostics import preserve
    return preserve(value,dict(ok=True, kind='remote-receipt', mode=value['mode'], expected=copy.deepcopy(value['expected']),
                effect=dict(state='committed', operation=op),
                **{k: copy.deepcopy(value[k]) for k in META if k in value}, **refs))


def project_result(op, value, role_code):
    if value.get('ok') is not True:
        code = value.get('error', {}).get('code', 'REMOTE_OPERATION_FAILED')
        if code == 'BUSY': code = 'OPERATION_LOCK_BUSY'
        observed_effect = value.get('effect', {})
        state = observed_effect.get('state') if observed_effect.get('operation') == op else None
        result = failure(code, effect=(state if state in ('not-executed','committed','unknown') else 'unknown')
                         if op in WRITES else None, operation=op)
        if op=='target_write' and isinstance(value.get('fileData'),dict):
            result['fileData']={k:v for k,v in value['fileData'].items() if k in ('recoveryOperationId','created','existing','remaining','recoveryRetained')}
        if op=='target_read' and code=='INVALID_INPUT':
            offsets=('previousValidOffset','nextValidOffset','nearestValidOffset')
            if (all(type(value.get(k)) is int and value[k]>=0 for k in offsets)
                    and value['previousValidOffset']<=value['nearestValidOffset']<=value['nextValidOffset']
                    and type(value.get('sha256')) is str and re.fullmatch(r'[0-9a-f]{64}',value['sha256'])):
                result.update({k:value[k] for k in (*offsets,'sha256')})
                result['error']['message']='offset must be a UTF-8 character boundary. Retry using a returned valid offset and the same sha256.'
        details = value.get('error', {}).get('details')
        from .project_plan_validation import public_details
        safe = public_details(details)
        if safe is not None:
            result['error']['details'] = copy.deepcopy(safe)
    else:
        allowed = set(OUTPUT['properties']) | set(FIELDS['connection_check'])
        ds.need(value.keys() <= allowed, 'OUTPUT_UNSUPPORTED')
        result, projection = public_view(value)
        result['projection'] = projection
        if op == 'connection_check':
            result['bridge'] = {k: value['bridge'][k] for k in ('pid', 'startTime', 'authorizationContract')}
            result['bridge']['profile'] = PROFILE
            result['bridge']['allowedOperations'] = sorted(contract.catalog(value['verifiedRole']))
            result['bridge']['allowedOperationsDigest'] = ds.digest(result['bridge']['allowedOperations'])
    from .project_diagnostics import preserve
    preserve(value,result)
    ds.need(type(role_code) is str and role_code and excludes_secret(result, role_code), 'SECRET_IN_OUTPUT')
    return result


@dataclass
class WorkerState:
    """Process-owned completion; reply_future belongs only to its transport loop."""
    cancel: threading.Event
    reply_future: asyncio.Future
    finished: threading.Event = field(default_factory=threading.Event)


class RemoteService:
    """Shared process worker and bounded recovery; Core remains the authority."""
    def __init__(self, path, paths, wire, *, deadline=DEADLINE, pending_after=25, entry_route=None):
        self.path, self.paths, self.wire, self.deadline = path, paths, wire, deadline
        self.entry_route = entry_route
        self.pending_after = min(pending_after, deadline)
        self.process_id = str(uuid.uuid4())
        self.gate = threading.Lock()
        self.workers = {}
        self._workers_lock = threading.Lock()
        self.closing = False
        self.inputs = InputStore()
        self.results = ResultStore()

    def owner(self, auth, operation, expected=None, fixed_read=None):
        from .project_connection import remote_owner
        self.paths.validate(self.path)
        with self.paths.guard():
            return remote_owner(self.path, auth, operation, self.process_id, expected=expected,fixed_read=fixed_read,runtime_paths=self.paths)

    @staticmethod
    def pending(call_id, operation):
        return dict(ok=False, kind='remote-pending', callId=call_id,
                    effect=dict(state='unknown', operation=operation), retryAfterMs=1000,
                    readWith=PENDING)

    def active_workers(self):
        with self._workers_lock:
            return sum(not w.finished.is_set() for w in self.workers.values())

    def explicit_cancel(self, entry):
        with self._workers_lock:
            worker = self.workers.get(entry)
        if worker:
            worker.cancel.set()

    def _finish_worker(self, entry, worker):
        # Never nest workers mutex inside the wire lock (D11-n1).
        clean = True
        try:
            self.wire.worker_finished(entry)
        except Exception:
            clean = False
        try:
            self.gate.release()
        except Exception:
            clean = False
        with self._workers_lock:
            worker.finished.set()
            if self.workers.get(entry) is worker:
                self.workers.pop(entry)
        return clean

    async def helper(self, request_id, op, args):
        auth = args['auth']
        if op == 'remote_result':
            fixed=args.get('fixedRead')
            ds.exact(args, ('auth','action','callId','fixedRead' if fixed is not None else 'expected'))
            ds.need(args['action'] in ('status', 'cancel'), 'INVALID_INPUT')
            from .project_protocol import validate
            if fixed is None:validate('cognition', dict(expected=args['expected']))
            owner, fresh = await asyncio.to_thread(self.owner, auth, 'list', args.get('expected'),fixed)
            call = self.results.get(owner, args['callId'])
            checked, fresh = await asyncio.to_thread(self.owner, auth, call.operation, args.get('expected'),fixed)
            ds.need(checked == owner, 'CREDENTIAL_STALE')
            if args['action'] == 'cancel' and not call.done.is_set():
                call.cancel.set()
            value = copy.deepcopy(call.result) if call.done.is_set() else self.pending(args['callId'], call.operation)
            observed = value.pop('expected', None)
            return dict(ok=bool(value.get('ok')), kind='remote-result', callId=args['callId'],
                        observedExpected=observed, freshExpected=fresh, result=value,
                        effect=dict(state=call.effect, operation=call.operation))
        contract.arguments(op, args)
        action = args['action']
        if action == 'start':
            operation = OPERATIONS.get(args['tool'])
            ds.need(operation is not None and operation not in STATIC | {'remote_input', 'remote_result', 'connection_check'}, 'INVALID_INPUT')
            owner, _ = await asyncio.to_thread(self.owner, auth, operation)
            return self.inputs.start(owner, owner[1:3], args['uploadId'], args['tool'], args['totalBytes'], args['sha256'])
        owner, _ = await asyncio.to_thread(self.owner, auth, 'list')
        if action == 'execute':
            # A released upload is recoverable only via its exact prior callId.
            try:
                prior = self.results.get(owner, args['callId'])
            except ds.DraftError as exc:
                if exc.code != 'RESULT_UNAVAILABLE': raise
            else:
                ds.need(prior.upload_id == args['uploadId'], 'OPERATION_CONFLICT')
                await asyncio.to_thread(self.owner, auth, prior.operation)
                return copy.deepcopy(prior.result) if prior.done.is_set() else self.pending(args['callId'], prior.operation)
        with self.inputs.lock:
            item = self.inputs._get(owner, args['uploadId'])
            operation = OPERATIONS[item.tool]
        checked, _ = await asyncio.to_thread(self.owner, auth, operation)
        ds.need(checked == owner, 'CREDENTIAL_STALE')
        if action == 'append':
            return self.inputs.append(owner, args['uploadId'], args['offset'], args['chunkBase64'])
        if action == 'discard':
            return self.inputs.discard(owner, args['uploadId'])
        tool, body = self.inputs.acquire(owner, args['uploadId'], args['callId'])
        try:
            return await self.call(request_id, tool, dict(body, auth=auth, remote=dict(callId=args['callId'])),
                                   upload_id=args['uploadId'])
        finally:
            with self.results.lock:
                if (owner, args['callId']) not in self.results.calls:
                    self.inputs.unclaim(owner, args['uploadId'], args['callId'])

    async def call(self, request_id, name, args, *, upload_id=None, header_auth=False):
        from .project_diagnostics import finalize
        op = OPERATIONS.get(name, 'unknown')
        hint=args.get('auth',{}).get('expectedRole') if type(args) is dict and type(args.get('auth')) is dict else None
        with ds.operation_effect(op, write=op in WRITES, entry='remote-service',role=hint):
            return finalize(await self._call_scoped(request_id, name, args, upload_id=upload_id,header_auth=header_auth), op)

    async def _call_scoped(self, request_id, name, args, *, upload_id=None, header_auth=False):
        ds.need(name in OPERATIONS, 'INVALID_INPUT')
        op = OPERATIONS[name]
        if op in STATIC:
            from .project_plan_read import display_arguments
            _,args=display_arguments(op,args)
            if op == 'connection_guide':
                from .project_connection_guide import payload
                return payload(args)
            if op == 'guide':
                from .project_guide import arguments
                arguments(args)
                return guide_payload(args)
            ds.exact(args, ())
            return orientation_payload()
        ds.need(type(args) is dict and 'auth' in args, 'UNAUTHENTICATED')
        auth = args['auth']; ds.exact(auth, ('roleCode', 'expectedRole', 'contextRef'))
        ds.need(auth['expectedRole'] in ('strategy', 'author', 'reviewer'), 'ROLE_DENIED')
        ds.need(type(auth['roleCode']) is str and len(auth['roleCode']) == 45, 'INVALID_ROLE_CODE')
        if op in ('remote_input', 'remote_result'):
            return await self.helper(request_id, op, args)
        business, extension = contract.arguments(op, args)
        ds.need(excludes_secret({k:v for k,v in business.items() if k != 'auth'}, auth['roleCode']), 'SECRET_IN_OUTPUT')
        # Reader operationId selects an existing canonical receipt; it is not
        # the identity of this new read request.
        call_id = (business.get('operationId') if op in WRITES else None) or extension.get('callId')
        memo = None
        owner = fresh = digest = None
        if call_id:
            owner, fresh = await asyncio.to_thread(self.owner, auth, op, None,business.get('fixedRead'))
            digest = ds.digest(dict(operation=op, arguments={k:v for k,v in business.items() if k != 'auth'},
                                    page=extension.get('page')))
        loop = asyncio.get_running_loop()
        done = loop.create_future()
        entry = self.wire.entry(request_id)
        worker = None
        gate_owned = False

        def retain(value, receipt=None):
            if memo is None:
                return value
            effect = 'committed' if receipt else value.get('effect', {}).get('state', 'unknown')
            unknown = failure('COMMIT_UNKNOWN', effect=effect, operation=op)
            from .project_diagnostics import preserve,compact
            preserve(value,unknown)
            try:
                retained = value
                if encoded_size(retained, stop_after=64*1024) > 64*1024:
                    retained = receipt or compact(value,op)
                self.results.finish(memo, retained, effect=effect)
                return value
            except Exception:
                try:
                    self.results.finish(memo, unknown, effect=effect)
                except Exception:
                    # Keep the reservation: an uncertain result must never enable replay.
                    pass
                return unknown

        try:
            with self._workers_lock:
                ds.need(not self.closing, 'BUSY')
                if call_id:
                    memo, created = self.results.reserve(owner, call_id, op, digest, self.gate, upload_id=upload_id,
                        expected=(business['expected'].get('session', business['expected'])
                                  if isinstance(business.get('expected'), dict) else business.get('expected')), fresh=fresh)
                    if not created:
                        return copy.deepcopy(memo.result) if memo.done.is_set() else self.pending(call_id, op)
                else:
                    ds.need(self.gate.acquire(False), 'BUSY')
                gate_owned = True
                worker = WorkerState(memo.cancel if memo else threading.Event(), done)
                self.workers[entry] = worker
                self.wire.worker_started(entry)
                if upload_id:
                    self.inputs.release(owner, upload_id)
        except Exception:
            if not gate_owned:
                raise  # Admission failed without acquiring resources or executing work.
            value = retain(failure('REMOTE_OPERATION_FAILED', effect='not-executed', operation=op))
            if worker is not None:
                self._finish_worker(entry, worker)
            else:
                self.gate.release()
            return value

        cancel = worker.cancel
        operation_scope = ds._effect.get()
        if operation_scope is not None:operation_scope.worker_owned = True

        def deliver(value):
            if not done.done():
                done.set_result(value)

        def work():
            from .project_plan_read import MCP_READ
            token = remote_token = guard_timer = None
            receipt = None
            entered = False
            owner_effect = None
            value = failure('REMOTE_OPERATION_FAILED', effect='unknown' if op in WRITES else None, operation=op)
            try:
                token = MCP_READ.set(True)
                remote_token = REMOTE_VIEW.set(True)
                guard_timer = threading.Timer(60, cancel.set)
                guard_timer.daemon = True
                guard_timer.start()
                self.paths.validate(self.path)
                with self.paths.guard():
                    entered = True
                    from .draft_protocol import definition_arguments,definition_result
                    options = {}
                    if getattr(self.paths, 'preview', None):
                        options.update(runtime_paths=self.paths, entry_route=self.entry_route)
                    elif op.startswith('handoff_') or getattr(self.paths, 'binding', None):
                        options['runtime_paths'] = self.paths
                    original = execute(self.path, op, definition_arguments(business) if op=='list' else business,
                                       cancel, **options)
                    if op=='list' and original.get('ok') and ('schemaFor' in business or 'readPage' in business):
                        catalog=contract.catalog(auth['expectedRole'] if header_auth else None)
                        original=definition_result(original,business,{n:contract.tool_definition(n,o,header_auth=header_auth) for n,o in catalog.items() if n==business.get('schemaFor')})
                    owner_effect=original.get('effect',{}).get('state')
                    receipt = committed_receipt(op, original)
                    if receipt and call_id: receipt['callId'] = call_id
                    if receipt and 'operationId' in business: receipt['operationId'] = business['operationId']
                    self.wire.receipt(entry, receipt)
                    value = project_result(op, original, auth['roleCode'])
                    if original.get('ok'):
                        if op in WRITES:
                            if encoded_size(value, stop_after=512*1024) > 512*1024:
                                value = receipt or failure('COMMIT_UNKNOWN', effect='unknown', operation=op)
                        elif extension.get('page') is not None or encoded_size(value, stop_after=RESPONSE_LIMIT-65536) > RESPONSE_LIMIT-65536:
                            # Correlation describes this delivery, not the stable
                            # document view. Carry it beside, not inside, pages.
                            part = bounded_page({k:v for k,v in value.items() if k!='diagnosticContext'},
                                                extension.get('page') or {'offset':0})
                            original_projection=value
                            value = dict(part, ok=True, mode=original.get('mode'), expected=original.get('expected'),
                                         projection=value.get('projection'), readWith=name)
                            from .project_diagnostics import preserve
                            preserve(original_projection,value)
                    ds.need(excludes_secret(value, auth['roleCode']), 'SECRET_IN_OUTPUT')
            except ds.DraftError as exc:
                value = failure(exc.code, effect=(owner_effect or 'unknown') if op in WRITES and entered else 'not-executed' if op in WRITES else None, operation=op)
                from .project_plan_validation import public_details
                safe=public_details(exc.payload()['error'].get('details'))
                if safe:value['error']['details']=safe
                if receipt: value = dict(receipt, error=value['error'])
            except Exception:
                value = failure('COMMIT_UNKNOWN' if op in WRITES else 'REMOTE_OPERATION_FAILED',
                                effect=((owner_effect or 'unknown') if entered else 'not-executed') if op in WRITES else None, operation=op)
                if receipt: value = dict(receipt, error=failure('REMOTE_OPERATION_FAILED')['error'])
            finally:
                try:
                    from .project_diagnostics import finalize
                    value = finalize(value, op)
                    value = retain(value, receipt)
                finally:
                    # Each resource is released once even if another cleanup fails.
                    for cleanup in (
                        lambda: guard_timer.cancel() if guard_timer is not None else None,
                        lambda: REMOTE_VIEW.reset(remote_token) if remote_token is not None else None,
                        lambda: MCP_READ.reset(token) if token is not None else None,
                    ):
                        try:
                            cleanup()
                        except Exception:
                            value = failure('COMMIT_UNKNOWN', effect=owner_effect or 'unknown' if op in WRITES else None, operation=op)
                    if not self._finish_worker(entry, worker):
                        value = failure('COMMIT_UNKNOWN', effect=owner_effect or 'unknown' if op in WRITES else None, operation=op)
                # Completion is independent of whether this delivery can run.
                if operation_scope is not None:
                    from .project_diagnostics import emit
                    emit(operation_scope, 'worker-finished', terminal=True)
                try:
                    loop.call_soon_threadsafe(deliver, value)
                except RuntimeError:
                    pass

        try:
            from contextvars import copy_context
            worker_context = copy_context()
            threading.Thread(target=lambda: worker_context.run(work), daemon=True, name='kmad-remote-operation').start()
        except Exception:
            try:
                if operation_scope is not None:operation_scope.worker_owned=False
                return retain(failure('RESOURCE_LIMIT', effect='not-executed', operation=op))
            finally:
                self._finish_worker(entry, worker)
        try:
            return await asyncio.wait_for(asyncio.shield(done), self.pending_after if memo else self.deadline)
        except asyncio.TimeoutError:
            if memo: return self.pending(call_id, op)
            cancel.set()
            return failure('COMMIT_UNKNOWN' if op in WRITES else 'TIMEOUT',
                           effect='unknown' if op in WRITES else None, operation=op)
        finally:
            if not memo and not worker.finished.is_set():
                cancel.set()

    async def close(self):
        with self._workers_lock:
            self.closing = True
            running = list(self.workers.values())
        for worker in running:
            worker.cancel.set()
        until = time.monotonic() + self.deadline
        while any(not worker.finished.is_set() for worker in running):
            remaining = until - time.monotonic()
            if remaining <= 0:
                break
            await asyncio.sleep(min(.02, remaining))


async def serve(path, *, runtime_paths=None):
    from mcp import MCPError, types
    from mcp.server import Server
    from .project_runtime_paths import RuntimePaths
    from .project_stdio import RemoteWire, remote_stdio
    wire = RemoteWire()
    runtime_paths = runtime_paths or RuntimePaths.production()
    if getattr(runtime_paths, 'binding', None):
        runtime_paths.bind_bridge(path)
    service = RemoteService(path, runtime_paths, wire, entry_route='tunnel-stdio')

    async def list_tools(ctx, params):
        return types.ListToolsResult(tools=[types.Tool(name=name, input_schema=contract.tool_definition(name,op)['inputSchema'],
            output_schema=public_tool_output(op), description=contract.tool_definition(name,op)['description'],
            annotations=types.ToolAnnotations(read_only_hint=op in STATIC or (op not in ('remote_input', 'remote_result') and contract.effect(op) == 'read'), destructive_hint=False,
                idempotent_hint=op in STATIC or (op not in ('remote_input', 'remote_result') and contract.effect(op) == 'read'), open_world_hint=False)) for name, op in OPERATIONS.items()])

    async def call_tool(ctx, params):
        op = OPERATIONS.get(params.name, 'unknown')
        with ds.operation_effect(op, write=op in WRITES, entry='remote-stdio'):
            return await call_tool_scoped(ctx, params)

    async def call_tool_scoped(ctx, params):
        from .project_plan_read import text_format, bounded_result
        format_mode = 'json'
        if params.name not in OPERATIONS: raise MCPError(-32602, 'Unsupported Remote tool')
        try:
            ds.need(not params.request_state and not params.input_responses)
            args = params.arguments if 'arguments' in params.model_fields_set else {}
            format_mode = text_format(OPERATIONS[params.name], args)
            try:
                value = await service.call(ctx.request_id, params.name, args)
            except asyncio.CancelledError:
                if ctx.cancel_requested:
                    service.explicit_cancel(wire.entry(ctx.request_id))
                raise
        except ds.DraftError as exc:
            if OPERATIONS[params.name] in ('connection_guide', 'guide'):
                raise MCPError(-32602, 'Invalid arguments') from None
            # Service validation raises only before launching execute. Worker
            # exceptions are converted inside work with their effect boundary.
            value = failure(exc.code, effect='not-executed', operation=OPERATIONS[params.name])
            from .project_diagnostics import preserve
            preserve(exc.payload(),value)
        from .project_diagnostics import finalize
        return bounded_result(types, finalize(value, OPERATIONS[params.name]), format_mode, operation=OPERATIONS[params.name])

    server = Server('kmad-project-remote', version='0.1.0', on_list_tools=list_tools, on_call_tool=call_tool)
    try:
        async with remote_stdio(wire) as (read, write):
            await server.run(read, write, server.create_initialization_options())
    finally:
        import anyio
        with anyio.CancelScope(shield=True):
            await service.close()
