"""Bounded volatile transfers. The caller must freshly authorize every action.

Ownership is the adapter's verified immutable identity/route tuple, never input
from the client. There is deliberately no filesystem persistence or Core write.
"""
import base64
import hashlib
import json
import threading
import time
from dataclasses import dataclass, field

from . import draft_store as ds
from .project_remote_contract import catalog, arguments
from .project_protocol import PLAN_WRITES, DESIGN_WRITES, IMPLEMENTATION_WRITES, COMPLETION_WRITES

CHUNK = 256 * 1024
TTL = 600
TOTAL = 128 * 1024 * 1024
PARTICIPANT_TOTAL = 32 * 1024 * 1024
STAGES = PLAN_WRITES | DESIGN_WRITES | IMPLEMENTATION_WRITES | COMPLETION_WRITES


def strict_json(raw, limit=16*1024*1024):
    def pairs(items):
        result = {}
        for key, value in items:
            ds.need(key not in result, 'INVALID_INPUT')
            result[key] = value
        return result
    ds.need(len(raw) <= limit, 'SIZE_LIMIT')
    try:
        value = json.loads(raw.decode('utf-8', errors='strict'), object_pairs_hook=pairs,
                           parse_constant=lambda _: ds.need(False, 'INVALID_INPUT'))
    except (ValueError, UnicodeError, RecursionError):
        raise ds.DraftError('INVALID_INPUT') from None
    # Reuse Core's depth, finite-number and UTF-8 checks after duplicate detection.
    ds.decode(raw, limit)
    return value


@dataclass
class Upload:
    owner: tuple
    participant: tuple
    tool: str
    total: int
    digest: str
    touched: float
    data: bytearray = field(default_factory=bytearray)
    last_offset: int = -1
    last_digest: str = ''
    sealed: bool = False
    call_id: str | None = None


class InputStore:
    def __init__(self, *, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.RLock()
        self.uploads = {}

    def _expire(self):
        now = self.clock()
        for key, item in list(self.uploads.items()):
            # Accepted workers own ResultStore and immediately release their
            # buffer. Every buffer still here is unaccepted and may expire.
            if now-item.touched >= TTL:
                del self.uploads[key]

    def _get(self, owner, upload_id):
        ds.uid(upload_id)
        self._expire()
        item = self.uploads.get((owner, upload_id))
        ds.need(item is not None, 'RESULT_UNAVAILABLE')
        item.touched = self.clock()
        return item

    @staticmethod
    def status(upload_id, item):
        return dict(ok=True, kind='remote-input', uploadId=upload_id,
                    receivedBytes=len(item.data), totalBytes=item.total,
                    sealed=item.sealed, callId=item.call_id, businessExecuted=False)

    def start(self, owner, participant, upload_id, tool, total, digest):
        ds.need(type(owner) is tuple and type(participant) is tuple, 'UNAUTHENTICATED')
        ds.uid(upload_id)
        from .project_revision import hexhash
        hexhash(digest)
        operations = catalog()
        ds.need(tool in operations and operations[tool] not in ('orientation', 'guide', 'connection_check', 'remote_input', 'remote_result'), 'INVALID_INPUT')
        operation = operations[tool]
        limit = 2*1024*1024 if operation.startswith('handoff_') else 4*1024*1024 if operation in STAGES or operation == 'plan_delta_preview' else 16*1024*1024
        ds.need(type(total) is int and 0 < total <= limit, 'SIZE_LIMIT')
        with self.lock:
            self._expire()
            previous = self.uploads.get((owner, upload_id))
            if previous:
                ds.need((previous.tool, previous.total, previous.digest) == (tool, total, digest), 'OPERATION_CONFLICT')
                return self.status(upload_id, previous)
            owned = [x for x in self.uploads.values() if x.participant == participant]
            ds.need(len(self.uploads) < 8 and len(owned) < 2 and
                    sum(x.total for x in self.uploads.values())+total <= TOTAL and
                    sum(x.total for x in owned)+total <= PARTICIPANT_TOTAL, 'RESOURCE_LIMIT')
            item = Upload(owner, participant, tool, total, digest, self.clock())
            self.uploads[owner, upload_id] = item
            return self.status(upload_id, item)

    def append(self, owner, upload_id, offset, encoded):
        ds.need(type(encoded) is str and len(encoded) <= 4*((CHUNK+2)//3), 'SIZE_LIMIT')
        try:
            chunk = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            raise ds.DraftError('INVALID_INPUT') from None
        ds.need(0 < len(chunk) <= CHUNK and type(offset) is int and offset >= 0, 'INVALID_INPUT')
        digest = hashlib.sha256(chunk).hexdigest()
        with self.lock:
            item = self._get(owner, upload_id)
            ds.need(item.call_id is None, 'OPERATION_CONFLICT')
            if offset == item.last_offset:
                ds.need(digest == item.last_digest, 'OPERATION_CONFLICT')
                return self.status(upload_id, item)
            ds.need(not item.sealed and offset == len(item.data) and offset+len(chunk) <= item.total, 'INVALID_INPUT')
            item.data.extend(chunk)
            item.last_offset, item.last_digest = offset, digest
            if len(item.data) == item.total:
                try:
                    ds.need(hashlib.sha256(item.data).hexdigest() == item.digest, 'INPUT_DIGEST_MISMATCH')
                    value = strict_json(item.data)
                    ds.need(type(value) is dict and not {'auth', 'remote'} & value.keys(), 'INVALID_INPUT')
                    operation = catalog()[item.tool]
                    arguments(operation, value, header_auth=True)
                    from .project_protocol import validate
                    validate(operation, value)
                    item.sealed = True
                except Exception:
                    # A failed seal cannot be resumed into a different payload.
                    del self.uploads[owner, upload_id]
                    raise
            return self.status(upload_id, item)

    def acquire(self, owner, upload_id, call_id):
        """Return the original arguments; dispatch reservation belongs to service.

        Repeated execute returns the same identity. It must be joined against the
        service's atomic owner/callId memo before any worker is started.
        """
        ds.uid(call_id)
        with self.lock:
            item = self._get(owner, upload_id)
            ds.need(item.sealed, 'INPUT_NOT_SEALED')
            ds.need(item.call_id in (None, call_id), 'OPERATION_CONFLICT')
            value = strict_json(item.data)
            from .project_participants import WRITES
            ds.need(catalog()[item.tool] not in WRITES or 'operationId' not in value or value['operationId'] == call_id, 'OPERATION_CONFLICT')
            item.call_id = call_id
            return item.tool, value

    def release(self, owner, upload_id):
        """Called only after the service's result reservation owns the call."""
        with self.lock:
            self.uploads.pop((owner, upload_id), None)

    def unclaim(self, owner, upload_id, call_id):
        """Undo a pre-dispatch claim after refusal; no worker owns this buffer."""
        with self.lock:
            item = self.uploads.get((owner, upload_id))
            if item is not None and item.call_id == call_id:
                item.call_id = None

    def discard(self, owner, upload_id):
        with self.lock:
            item = self._get(owner, upload_id)
            ds.need(item.call_id is None, 'OPERATION_CONFLICT')
            del self.uploads[owner, upload_id]
            return dict(ok=True, kind='remote-input', uploadId=upload_id, discarded=True, businessExecuted=False)


@dataclass
class Call:
    owner: tuple
    operation: str
    digest: str
    touched: float
    cancel: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    result: dict | None = None
    effect: str = 'unknown'
    upload_id: str | None = None


class ResultStore:
    """A small process-local recovery memo, never a canonical receipt ledger."""
    def __init__(self, *, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.RLock()
        self.calls = {}

    def _expire(self):
        for key, call in list(self.calls.items()):
            if call.done.is_set() and self.clock()-call.touched >= TTL:
                del self.calls[key]

    def reserve(self, owner, call_id, operation, digest, gate, *, upload_id=None, expected=None, fresh=None):
        ds.uid(call_id)
        with self.lock:
            self._expire()
            prior = self.calls.get((owner, call_id))
            if prior:
                ds.need((prior.operation, prior.digest, prior.upload_id) == (operation, digest, upload_id), 'OPERATION_CONFLICT')
                return prior, False
            if expected is not None: ds.need(expected == fresh, 'STALE')
            ds.need(len(self.calls) < 256, 'RESOURCE_LIMIT')
            ds.need(gate.acquire(False), 'BUSY')
            call = Call(owner, operation, digest, self.clock(), upload_id=upload_id)
            self.calls[owner, call_id] = call
            return call, True

    def get(self, owner, call_id):
        ds.uid(call_id)
        with self.lock:
            self._expire()
            call = self.calls.get((owner, call_id))
            ds.need(call is not None, 'RESULT_UNAVAILABLE')
            return call

    def finish(self, call, result, *, effect):
        # Projection/secret checks are a prerequisite imposed on the service.
        raw = ds.encode(result)
        ds.need(len(raw) <= 64*1024, 'SIZE_LIMIT')
        with self.lock:
            ds.need(not call.done.is_set(), 'OPERATION_CONFLICT')
            call.result = strict_json(raw)
            call.effect = effect
            call.touched = self.clock()
            call.done.set()
