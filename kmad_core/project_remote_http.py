"""Authenticated, stateless loopback MCP entry. No credentials are persisted.

The native host owns nonsecret bindings. The SDK owns HTTP protocol handling;
this adapter narrows admission, version negotiation and authorization. Workers
are owned by RemoteService, independently of a single HTTP transport.
"""
from .project_guide import DESCRIPTION as GUIDE_DESCRIPTION
import asyncio
import contextvars
import copy
import json
import uuid
import threading
import time

from . import draft_store as ds
from .project_participants import Registry
from .project_remote import (RemoteService, OPERATIONS, STATIC, REQUEST_LIMIT,
                             RESPONSE_LIMIT, failure, public_tool_output)
from . import project_remote_contract as contract
from .project_remote_transfer import strict_json
from .project_stdio import RemoteWire, RemoteEntry

VERSION = '2025-11-25'
SMALL_BODY = 64 * 1024
RAW_BUDGET = 64 * 1024 * 1024
BODY_DEADLINE = 30
REQUEST = contextvars.ContextVar('remote_http_request')


def validate_binding(value):
    ds.exact(value, ('bindingId', 'installationId', 'participantId', 'expectedRole',
                    'credentialRevision', 'path', 'host', 'port', 'header'))
    for key in ('bindingId', 'installationId', 'participantId'): ds.uid(value[key])
    ds.need(value['expectedRole'] in ('strategy', 'author', 'reviewer'), 'INVALID_INPUT')
    ds.need(type(value['credentialRevision']) is int and value['credentialRevision'] >= 1, 'INVALID_INPUT')
    ds.need(value['path'] == '/kmad/mcp/'+value['bindingId'], 'INVALID_INPUT')
    import re
    ds.need(type(value['host']) is str and re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?', value['host'])
            and '..' not in value['host'], 'INVALID_INPUT')
    ds.need(type(value['port']) is int and 1024 <= value['port'] <= 65535, 'INVALID_INPUT')
    ds.need(value['header'] in ('bearer', 'x-kmad-key'), 'INVALID_INPUT')
    return copy.deepcopy(value)


class RemoteHTTP:
    def __init__(self, path, paths, bindings, *, pending_after=25):
        from mcp import MCPError, types
        from mcp.server import Server
        from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
        from mcp.server.transport_security import TransportSecuritySettings
        self.path, self.paths = path, paths
        rows = [validate_binding(v) for v in bindings]
        ds.need(bool(rows) and len({v['path'] for v in rows}) == len(rows), 'INVALID_INPUT')
        ds.need(len({v['port'] for v in rows}) == 1, 'INVALID_INPUT')
        self.bindings = {v['path']: v for v in rows}
        self.wire = RemoteWire()
        self.service = RemoteService(path, paths, self.wire, pending_after=pending_after, entry_route='shared-https')
        self.inflight = 0
        self._body_lock = threading.Lock()
        self._small_bodies = self._large_bodies = self._large_bytes = 0
        self.observed_versions = set()  # Nonsecret protocol evidence only.

        async def list_tools(ctx, params):
            auth, _ = REQUEST.get()
            self.observed_versions.add(ctx.protocol_version)
            return types.ListToolsResult(tools=[types.Tool(name=name,
                input_schema=contract.tool_definition(name,op,header_auth=True)['inputSchema'], output_schema=public_tool_output(op),
                description=contract.tool_definition(name,op,header_auth=True)['description'],
                annotations=types.ToolAnnotations(read_only_hint=op in STATIC or
                    (op not in ('remote_input', 'remote_result') and contract.effect(op) == 'read'),
                    destructive_hint=False, idempotent_hint=True if op == 'connection_guide' else None, open_world_hint=False))
                for name, op in contract.catalog(auth['expectedRole']).items()])

        async def call_tool(ctx, params):
            from .project_participants import WRITES
            op = OPERATIONS.get(params.name, 'unknown')
            with ds.operation_effect(op, write=op in WRITES, entry='remote-http'):
                return await call_tool_scoped(ctx, params)

        async def call_tool_scoped(ctx, params):
            auth, rid = REQUEST.get()
            self.observed_versions.add(ctx.protocol_version)
            op = OPERATIONS.get(params.name)
            from .project_plan_read import text_format, bounded_result
            format_mode = 'json'
            try:
                ds.need(params.name in contract.catalog(auth['expectedRole']), 'ROLE_DENIED')
                ds.need(not params.request_state and not params.input_responses, 'INVALID_INPUT')
                args = params.arguments if 'arguments' in params.model_fields_set else {}
                ds.need(type(args) is dict and 'auth' not in args, 'INVALID_INPUT')
                format_mode = text_format(op, args)
                args = copy.deepcopy(args)
                if op not in STATIC: args['auth'] = auth
                with self.wire.lock:
                    self.wire.pending[rid] = RemoteEntry(rid, op, text_format=format_mode)
                # SDK cancellation at POST teardown is deliberately not a
                # request to cancel a process-owned identified worker.
                value = await self.service.call(rid, params.name, args,header_auth=True)
            except ds.DraftError as exc:
                if op in ('connection_guide', 'guide'):
                    raise MCPError(-32602, 'Invalid arguments') from None
                value = failure(exc.code, effect='not-executed', operation=op)
                from .project_diagnostics import preserve
                preserve(exc.payload(),value)
            from .project_diagnostics import finalize
            return bounded_result(types, finalize(value, op), format_mode, operation=op)

        server = Server('kmad-project-remote-http', version='0.1.0',
                        on_list_tools=list_tools, on_call_tool=call_tool)
        hosts = sorted({v['host'] for v in rows} | {'127.0.0.1:'+str(rows[0]['port'])})
        self.manager = StreamableHTTPSessionManager(server, stateless=True, json_response=True,
            event_store=None, max_request_body_size=REQUEST_LIMIT,
            security_settings=TransportSecuritySettings(allowed_hosts=hosts,
                allowed_origins=['https://'+v['host'] for v in rows]))

    def authenticate(self, binding, code):
        self.paths.validate(self.path)
        with self.paths.guard():
            registry = Registry(self.path)
            with registry.lock(timeout=1):
                c = registry.authenticate_code(code, binding['expectedRole'], binding['participantId'])
                ds.need(c.installation == binding['installationId'] and
                        c.credential_revision == binding['credentialRevision'], 'CREDENTIAL_STALE')
                registry.verify(c)
        return dict(roleCode=code, expectedRole=c.role, contextRef=c.participant)

    @staticmethod
    async def reject(send, status, code):
        headers = [(b'content-type', b'application/json'), (b'cache-control', b'no-store')]
        if status == 503: headers.append((b'retry-after', b'1'))
        await send(dict(type='http.response.start', status=status, headers=headers))
        await send(dict(type='http.response.body', body=ds.encode(dict(error=code))))

    def reserve_body(self, amount, *, previous=None):
        small = amount <= SMALL_BODY
        with self._body_lock:
            ds.need((self._small_bodies < 4 if small else
                self._large_bodies < 60 and self._large_bytes + amount <= RAW_BUDGET - 4*SMALL_BODY), 'TRY_LATER')
            if small: self._small_bodies += 1
            else:
                self._large_bodies += 1
                self._large_bytes += amount
            if previous is not None:
                self._release_body_locked(previous)
        return amount, small

    def _release_body_locked(self, reservation):
        amount, small = reservation
        if small: self._small_bodies -= 1
        else:
            self._large_bodies -= 1
            self._large_bytes -= amount

    def release_body(self, reservation):
        with self._body_lock: self._release_body_locked(reservation)

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            await self.lifespan(receive, send)
            return
        if scope['type'] != 'http': return
        if self.inflight >= 64:
            await self.reject(send, 503, 'TRY_LATER'); return
        self.inflight += 1
        token = None
        reservation = None
        rid = str(uuid.uuid4())
        try:
            binding = self.bindings.get(scope['path'])
            if binding is None:
                await self.reject(send, 404, 'ENDPOINT_UNAVAILABLE'); return
            headers = {}
            for k, v in scope.get('headers', []): headers.setdefault(k.lower(), []).append(v)
            def one(key, *, optional=False):
                rows = headers.get(key, [])
                ds.need((optional and not rows) or len(rows) == 1, 'INVALID_HEADER')
                return rows[0].decode('ascii') if rows else None
            host = one(b'host')
            ds.need(host in (binding['host'], '127.0.0.1:'+str(binding['port'])), 'INVALID_HOST')
            origin = one(b'origin', optional=True)
            ds.need(origin in (None, 'https://'+binding['host']), 'INVALID_ORIGIN')
            ds.need(not headers.get(b'mcp-session-id'), 'INVALID_HEADER')
            if binding['header'] == 'bearer':
                ds.need(not headers.get(b'x-kmad-key'), 'INVALID_HEADER')
                raw_auth = one(b'authorization')
                ds.need(raw_auth.startswith('Bearer '), 'UNAUTHENTICATED')
                code = raw_auth[7:]
            else:
                ds.need(not headers.get(b'authorization'), 'INVALID_HEADER')
                code = one(b'x-kmad-key')
            auth = await asyncio.to_thread(self.authenticate, binding, code)
            if scope['method'] != 'POST':
                await self.reject(send, 405, 'METHOD_NOT_ALLOWED'); return
            length = one(b'content-length', optional=True)
            transfer = one(b'transfer-encoding', optional=True)
            ds.need(transfer in (None, 'chunked') and not (transfer and length is not None), 'INVALID_HEADER')
            ds.need(length is None or length.isascii() and length.isdecimal(), 'INVALID_HEADER')
            declared = int(length) if length is not None else None
            if declared is not None and declared > REQUEST_LIMIT:
                await self.reject(send, 413, 'SIZE_LIMIT'); return
            reservation = self.reserve_body(SMALL_BODY if declared is None else declared)
            body_started = time.monotonic()
            body = bytearray()
            while True:
                event = await asyncio.wait_for(receive(), max(0, BODY_DEADLINE - (time.monotonic()-body_started)))
                if event['type'] == 'http.disconnect': return
                piece = event.get('body', b'')
                received = len(body)+len(piece)
                if received > REQUEST_LIMIT:
                    await self.reject(send, 413, 'SIZE_LIMIT'); return
                ds.need(declared is None or received <= declared, 'INVALID_BODY_LENGTH')
                if declared is None and received > SMALL_BODY and reservation[1]:
                    reservation = self.reserve_body(REQUEST_LIMIT, previous=reservation)
                body.extend(piece)
                if not event.get('more_body'): break
            ds.need(declared is None or len(body) == declared, 'INVALID_BODY_LENGTH')
            frame = strict_json(body, REQUEST_LIMIT)
            ds.need(type(frame) is dict and frame.get('jsonrpc') == '2.0' and
                    frame.keys() <= {'jsonrpc','method','id','params'}, 'INVALID_INPUT')
            method = frame.get('method')
            ds.need(method in ('initialize','notifications/initialized','notifications/cancelled',
                               'tools/list','tools/call','ping'), 'INVALID_INPUT')
            if 'id' in frame:
                wire_id = frame['id']
                ds.need((type(wire_id) is int and abs(wire_id) <= 2**53-1) or
                        (type(wire_id) is str and len(wire_id.encode()) <= 128 and code not in wire_id), 'INVALID_INPUT')
            else:
                ds.need(method in ('notifications/initialized','notifications/cancelled'), 'INVALID_INPUT')
            params = frame.get('params', {})
            ds.need(type(params) is dict, 'INVALID_INPUT')
            version = one(b'mcp-protocol-version', optional=method == 'initialize')
            if method == 'initialize':
                ds.need(type(params.get('protocolVersion')) is str and
                        params.keys() <= {'protocolVersion','clientInfo','capabilities'}, 'INVALID_INPUT')
                # Narrow the SDK's negotiation input AND connection seed; never
                # merely rewrite the outward initialize response.
                params['protocolVersion'] = VERSION
                frame['params'] = params
                body = ds.encode(frame)
            else:
                ds.need(version == VERSION, 'PROTOCOL_VERSION_UNSUPPORTED')
            if method == 'tools/call':
                ds.need(params.keys() <= {'name','arguments'} and type(params.get('name')) is str, 'INVALID_INPUT')
                ds.need(type(params.get('arguments', {})) is dict and 'auth' not in params.get('arguments', {}), 'INVALID_INPUT')
            if method == 'notifications/cancelled':
                # A later POST cannot identify an earlier POST's wire entry.
                await self.reject(send, 202, 'USE_REMOTE_RESULT_CANCEL'); return
            inner_scope = dict(scope, headers=[(k,v) for k,v in scope['headers']
                if k.lower() not in (b'mcp-protocol-version', b'content-length', b'authorization', b'x-kmad-key')]
                + [(b'mcp-protocol-version', VERSION.encode()), (b'content-length', str(len(body)).encode())])
            token = REQUEST.set((auth, rid))
            consumed = False
            async def inner_receive():
                nonlocal consumed
                if not consumed:
                    consumed = True
                    return dict(type='http.request', body=bytes(body), more_body=False)
                return await receive()
            start = None
            chunks = bytearray()
            overflow = False
            async def checked_send(message):
                nonlocal start, overflow
                if message['type'] == 'http.response.start':
                    start = dict(message)
                    start['headers'] = [(k,v) for k,v in message.get('headers', []) if k.lower() != b'mcp-session-id']
                elif message['type'] == 'http.response.body':
                    piece = message.get('body', b'')
                    if len(chunks)+len(piece) > RESPONSE_LIMIT: overflow = True
                    if not overflow: chunks.extend(piece)
            await self.manager.handle_request(inner_scope, inner_receive, checked_send)
            if overflow:
                with self.wire.lock: entry = self.wire.pending.get(rid)
                value = entry.receipt if entry is not None else None
                if value is None:
                    from .project_participants import WRITES
                    op = entry.operation if entry is not None else None
                    value = failure('COMMIT_UNKNOWN' if op in WRITES else 'SIZE_LIMIT',
                                    effect='unknown' if op in WRITES else None, operation=op)
                from .project_plan_read import result_payload
                payload = dict(jsonrpc='2.0', id=frame.get('id'),
                    result=result_payload(value, entry.text_format if entry is not None else 'json'))
                await send(dict(type='http.response.start',status=200,headers=[(b'content-type',b'application/json')]))
                await send(dict(type='http.response.body',body=ds.encode(payload)))
            elif start:
                # SDK errors can include validation details. Suppress their raw
                # body; never log or echo malformed request data or credentials.
                if start['status'] >= 400:
                    await self.reject(send, start['status'], 'MCP_REQUEST_REJECTED')
                else:
                    # Tool schemas legitimately nest deeper than business
                    # inputs. This is bounded SDK output, not untrusted input.
                    parsed = json.loads(chunks) if chunks else None
                    if isinstance(parsed, dict) and 'error' in parsed:
                        parsed['error'] = dict(code=-32602, message='MCP request rejected')
                        chunks = ds.encode(parsed)
                        start['headers'] = [(k,v) for k,v in start['headers'] if k.lower() != b'content-length']
                    ds.need(code.encode() not in chunks, 'SECRET_IN_OUTPUT')
                    await send(start)
                    await send(dict(type='http.response.body', body=bytes(chunks)))
        except asyncio.TimeoutError:
            await self.reject(send, 408, 'BODY_TIMEOUT')
        except ds.DraftError as exc:
            status = 401 if exc.code in ('UNAUTHENTICATED','ROLE_MISMATCH','CREDENTIAL_STALE','CONTEXT_MISMATCH','UNREGISTERED') else 400
            if exc.code in ('BUSY', 'TRY_LATER'): status = 503
            await self.reject(send, status, exc.code)
        except (ValueError, UnicodeError, KeyError, TypeError):
            await self.reject(send, 400, 'INVALID_INPUT')
        finally:
            if token is not None: REQUEST.reset(token)
            with self.wire.lock:
                entry = self.wire.pending.get(rid)
                # An accepted worker can outlive its HTTP request. Keep its
                # raw-input reservation until the worker releases that input.
                if entry is not None and entry.running and reservation is not None:
                    held = reservation
                    entry.release_body = lambda: self.release_body(held)
                    reservation = None
            if entry is not None: self.wire.sent(entry)
            if reservation is not None: self.release_body(reservation)
            self.inflight -= 1

    async def lifespan(self, receive, send):
        import anyio
        async with self.manager.run():
            await receive()
            await send(dict(type='lifespan.startup.complete'))
            await receive()
            with anyio.CancelScope(shield=True): await self.service.close()
            await send(dict(type='lifespan.shutdown.complete'))
