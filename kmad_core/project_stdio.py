"""Inspect raw delta calls before the pinned SDK collapses duplicate members."""
import json
import sys
from dataclasses import dataclass
from contextlib import asynccontextmanager

DUPLICATE_TOOL = 'kmad_internal_rejected_duplicate_json'
DELTA_TOOLS = ('kmad_plan_delta_preview', 'kmad_plan_delta_save')


def checked_frame(line):
    duplicate = False

    def object_from_pairs(pairs):
        nonlocal duplicate
        value = dict(pairs)
        duplicate |= len(value) != len(pairs)
        return value

    try:
        frame = json.loads(line, object_pairs_hook=object_from_pairs)
    except (ValueError, RecursionError):
        return line
    if not duplicate or not isinstance(frame, dict) or 'method' not in frame:
        return line
    if 'id' not in frame:
        return None
    params = frame.get('params')
    if (frame['method'] != 'tools/call' or not isinstance(params, dict)
            or params.get('name') not in DELTA_TOOLS):
        return line
    if type(frame['id']) not in (str, int):
        return None
    # Only the correlation id crosses this boundary. The handler rejects this
    # internal name before authorization, routing or execution.
    return json.dumps(dict(jsonrpc='2.0', id=frame['id'], method='tools/call',
                           params=dict(name=DUPLICATE_TOOL, arguments={})))


@asynccontextmanager
async def project_stdio():
    import anyio
    from mcp.server import stdio
    try:
        claim, diversion, wrapper = stdio._claim_fd, stdio._open_stdin_diversion, stdio._UnownedTextWrapper
    except AttributeError:
        raise RuntimeError('Incompatible MCP stdio interface. Restore the project-pinned mcp==2.3.0.') from None
    buffer, restore = claim(0, sys.stdin, 'rb', diversion)
    try:
        stream = anyio.wrap_file(wrapper(buffer, encoding='utf-8', errors='replace'))

        async def frames():
            async for line in stream:
                checked = checked_frame(line)
                if checked is not None:
                    yield checked

        async with stdio.stdio_server(stdin=frames()) as pair:
            yield pair
    finally:
        if restore:
            restore()


class RemoteFrameError(ValueError):
    """Fixed diagnostic only; never carries a frame or credential."""


@dataclass(eq=False)
class RemoteEntry:
    rid: object
    operation: object
    running: bool = False
    sent: bool = False
    receipt: object = None
    text_format: str = 'json'
    release_body: object = None


class RemoteWire:
    """Bounded frame and in-flight correlation; no auth or request body retained."""
    def __init__(self):
        import threading
        self.pending = {}
        self.lock = threading.Lock()

    def accept(self, raw):
        from .project_remote import REQUEST_LIMIT, OPERATIONS
        from . import draft_store as ds
        try:
            if len(raw) > REQUEST_LIMIT: raise ValueError()
            def pairs(items):
                value = {}
                for key, val in items:
                    if key in value: raise ValueError()
                    value[key] = val
                return value
            text = raw.decode('utf-8', errors='strict')
            frame = json.loads(text, object_pairs_hook=pairs, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
            # The existing strict JSON checks also bound nesting and unsafe numbers.
            ds.decode(raw, REQUEST_LIMIT)
            if type(frame) is not dict or frame.get('jsonrpc') != '2.0': raise ValueError()
            if not set(frame) <= {'jsonrpc', 'id', 'method', 'params'}: raise ValueError()
            if type(frame.get('method')) is not str: raise ValueError()
            if 'params' in frame and type(frame['params']) is not dict: raise ValueError()
            if 'id' not in frame:
                if frame['method'] not in ('notifications/initialized', 'notifications/cancelled'): raise ValueError()
                return text
            rid = frame['id']
            if not ((type(rid) is int and abs(rid) <= 2**53-1) or
                    (type(rid) is str and len(rid.encode()) <= 128)):
                raise ValueError()
            params = frame.get('params', {})
            if frame['method'] == 'tools/call':
                if not set(params) <= {'name', 'arguments', '_meta'}: raise ValueError()
                if type(params.get('name')) is not str: raise ValueError()
                args = params.get('arguments', {})
                auth = args.get('auth', {}) if type(args) is dict else {}
                code = auth.get('roleCode') if type(auth) is dict else None
                if type(code) is str and code and type(rid) is str and code in rid:
                    raise ValueError()  # Never reflect an auth secret as a correlation id.
            with self.lock:
                if rid in self.pending: raise ValueError()
                operation = OPERATIONS.get(params.get('name')) if frame['method'] == 'tools/call' else None
                from .project_plan_read import READABLE_OPERATIONS
                args = params.get('arguments', {})
                mode = args.get('textFormat') if type(args) is dict else None
                self.pending[rid] = RemoteEntry(rid, operation, text_format='readable' if operation in READABLE_OPERATIONS and mode == 'readable' else 'json')
            return text
        except Exception:
            raise RemoteFrameError('REMOTE_FRAME_REJECTED') from None

    def entry(self, rid):
        with self.lock:
            return self.pending[rid]

    def worker_started(self, entry):
        with self.lock:
            entry.running = True

    def worker_finished(self, entry):
        with self.lock:
            entry.running = False
            release, entry.release_body = entry.release_body, None
        if release is not None: release()

    def receipt(self, entry, value):
        with self.lock:
            if not entry.sent and self.pending.get(entry.rid) is entry:
                entry.receipt = value

    def response(self, text):
        from .project_remote import RESPONSE_LIMIT, WRITES, failure
        raw = text.rstrip('\n').encode('utf-8')
        value = json.loads(raw)
        rid = value.get('id')
        with self.lock:
            entry = self.pending.get(rid)
            if entry is None or entry.sent: raise RemoteFrameError('REMOTE_RESPONSE_REJECTED')
            if 'error' in value:
                # SDK validation errors may quote raw inputs. Keep only the numeric code.
                value['error'] = dict(code=value['error']['code'], message='Remote protocol request rejected')
                raw = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()
            if len(raw) > RESPONSE_LIMIT:
                result = entry.receipt
                if result is None:
                    op = entry.operation
                    result = failure('COMMIT_UNKNOWN' if op in WRITES else 'SIZE_LIMIT',
                                     effect='unknown' if op in WRITES else None, operation=op)
                from .project_plan_read import result_payload
                value = dict(jsonrpc='2.0', id=rid, result=result_payload(result, entry.text_format))
                raw = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()
                if len(raw) > RESPONSE_LIMIT: raise RemoteFrameError('REMOTE_RESPONSE_REJECTED')
            return raw.decode() + '\n'

    def sent(self, entry):
        with self.lock:
            entry.sent = True
            entry.receipt = None
            if self.pending.get(entry.rid) is entry:
                self.pending.pop(entry.rid)


@asynccontextmanager
async def remote_stdio(wire):
    """Same pinned SDK, with bounded bytes before parsing and after serialization."""
    import anyio
    from mcp.server import stdio
    from .project_remote import REQUEST_LIMIT
    incoming, restore_in = stdio._claim_fd(0, sys.stdin, 'rb', stdio._open_stdin_diversion)
    restore_out = None
    try:
        outgoing, restore_out = stdio._claim_fd(1, sys.stdout, 'wb', stdio._open_stdout_diversion)
        sink = anyio.wrap_file(stdio._UnownedTextWrapper(outgoing, encoding='utf-8'))

        async def frames():
            while True:
                # +2 includes a possible delimiter without accepting an oversized body.
                raw = await anyio.to_thread.run_sync(incoming.readline, REQUEST_LIMIT + 2, abandon_on_cancel=True)
                if not raw: return
                if not raw.endswith(b'\n'): raise RemoteFrameError('REMOTE_FRAME_REJECTED')
                yield wire.accept(raw[:-1])

        class Output:
            async def write(self, text):
                entry = wire.entry(json.loads(text)['id'])
                checked = wire.response(text)
                await sink.write(checked)
                await sink.flush()
                wire.sent(entry)

            async def flush(self):
                await sink.flush()

        class Input:
            # Use the pinned SDK's settlement hook, not receipt of a cancel
            # notification or CancelledError (which also occurs at shutdown).
            def __init__(self, stream): self.stream = stream
            def __aiter__(self): return self
            async def __anext__(self):
                try: return await self.receive()
                except anyio.EndOfStream: raise StopAsyncIteration
            async def receive(self):
                from mcp import types
                from mcp.shared.message import ServerMessageMetadata
                message = await self.stream.receive()
                if not isinstance(message, Exception) and isinstance(message.message, types.JSONRPCRequest):
                    entry = wire.entry(message.message.id)
                    async def unanswered(): wire.sent(entry)
                    message.metadata = ServerMessageMetadata(request_context=entry, on_request_unanswered=unanswered)
                return message
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return await self.stream.__aexit__(*args)
            async def aclose(self): await self.stream.aclose()

        async with stdio.stdio_server(stdin=frames(), stdout=Output()) as (read, write):
            yield Input(read), write
    finally:
        if restore_out: restore_out()
        if restore_in: restore_in()
