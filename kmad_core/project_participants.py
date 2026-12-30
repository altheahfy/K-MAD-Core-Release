"""Installation credentials for trusted Project entry points.

No public MCP management API. Native host owns enrollment. DPAPI protects
ordinary file reads, not arbitrary code running as the same Windows user.
Lock order: this store, Project session, Project document.
"""
from __future__ import annotations

import copy
import base64
from contextlib import nullcontext
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import uuid

from . import draft_store as ds
from .project_document import locked, holds_lock, publish, safe_path, check_handle

ROLES = ('strategy', 'author', 'reviewer')
PRE_WRITES = {
    'strategy': frozenset(('update', 'save', 'revision_save', 'revision_withdraw',
                           'assessment_save', 'assessment_withdraw', 'outcome_save', 'outcome_withdraw')),
    'author': frozenset(), 'reviewer': frozenset(('revision_review',)),
}
PLAN_WRITES = {
    'strategy': frozenset(('plan_context_capture', 'plan_observation_write', 'plan_strategy_feedback_write')),
    'author': frozenset(('plan_source_scan', 'plan_context_capture', 'plan_observation_write', 'plan_save',
                         'plan_withdraw', 'plan_a_check', 'plan_feedback_response', 'plan_delta_save', 'plan_import')),
    'reviewer': frozenset(('plan_source_scan', 'plan_context_capture', 'plan_observation_write', 'plan_review_submit')),
}
DESIGN_WRITES = {'author': frozenset(('design_submit', 'design_withdraw', 'design_bind_round')),
                 'reviewer': frozenset(('design_evaluate',)), 'strategy': frozenset()}
IMPLEMENTATION_WRITES = {'author': frozenset(('implementation_submit','implementation_withdraw')),
                         'reviewer': frozenset(('implementation_evaluate',)), 'strategy': frozenset()}
COMPLETION_WRITES = {'author': frozenset(('completion_submit','completion_withdraw')),
                     'reviewer': frozenset(('completion_evaluate',)), 'strategy': frozenset()}
HANDOFF_WRITES = frozenset(('handoff_publish',))
from .project_work_schema import WRITES as COMMON_WRITES, allowed as common_allowed
FILE_WRITES = frozenset(('target_write',))
WRITES = COMMON_WRITES | FILE_WRITES | HANDOFF_WRITES | frozenset().union(*PRE_WRITES.values(), *PLAN_WRITES.values(), *DESIGN_WRITES.values(), *IMPLEMENTATION_WRITES.values(), *COMPLETION_WRITES.values())


def _retry_id(namespace, name):
    # Stable across retry of one native operation; never an authentication token.
    return str(uuid.UUID(bytes=hashlib.sha256((namespace + ':' + name).encode()).digest()[:16], version=4))


class _Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def _crypt(raw, decrypt=False):
    ds.need(os.name == 'nt', 'CREDENTIAL_STORAGE_UNAVAILABLE')
    buf = ctypes.create_string_buffer(raw)
    source = _Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    target = _Blob()
    api = ctypes.WinDLL('crypt32', use_last_error=True)
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    fn.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    fn.restype = wintypes.BOOL
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ds.DraftError('CREDENTIAL_STORAGE_UNAVAILABLE')
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        free = ctypes.WinDLL('kernel32').LocalFree
        free.argtypes = [ctypes.c_void_p]; free.restype = ctypes.c_void_p
        free(target.data)


@dataclass(frozen=True)
class Connection:
    installation: str
    participant: str
    selector: str
    role: str
    authorization_revision: int
    credential_revision: int
    secret: bytes = field(repr=False)
    credential_mode: str = "profile"

    def provenance(self):
        return dict(installationId=self.installation, participantId=self.participant,
                    role=self.role, authorizationRevision=self.authorization_revision,
                    credentialRevision=self.credential_revision)


def validate(value):
    ds.exact(value, ('schemaVersion', 'installationId', 'revision', 'participants', 'operations'))
    ds.need(type(value['schemaVersion']) is int and value['schemaVersion'] in (1, 2), 'UNKNOWN_SCHEMA_VERSION'); ds.uid(value['installationId']); ds.integer(value['revision'], 0)
    ds.need(type(value['participants']) is dict and type(value['operations']) is dict)
    selectors = set()
    for pid, p in value['participants'].items():
        ds.uid(pid)
        ds.exact(p, ('selector', 'name', 'role', 'connection', 'nonContribution', 'sourceRefs',
                     'authorizationRevision', 'credentialRevision', 'status', 'verifier', 'replaces')+
                 (('generationOperationId',) if 'generationOperationId' in p else ()) +
                 (('credentialMode',) if value['schemaVersion'] == 2 else ()))
        if value['schemaVersion'] == 2: ds.need(p['credentialMode'] in ('profile', 'code'))
        if 'generationOperationId' in p: ds.uid(p['generationOperationId'])
        ds.uid(p['selector']); ds.need(p['selector'] not in selectors); selectors.add(p['selector'])
        for k in ('name', 'connection', 'nonContribution'): ds.text(p[k], empty=(k == 'nonContribution'))
        ds.need(p['role'] in ROLES and p['status'] in ('active', 'revoked'))
        for k in ('authorizationRevision', 'credentialRevision'): ds.integer(p[k]); ds.need(p[k] > 0)
        ds.need(type(p['verifier']) is str and len(p['verifier']) == 64 and all(c in '0123456789abcdef' for c in p['verifier']))
        ds.need(type(p['sourceRefs']) is list)
        for ref in p['sourceRefs']: ds.text(ref)
        if p['replaces'] is not None: ds.need(p['replaces'] in value['participants'])
    for oid, item in value['operations'].items():
        ds.uid(oid); ds.exact(item, ('inputDigest', 'result') + (('metadata',) if 'metadata' in item else ()))
        ds.need(type(item['inputDigest']) is str and len(item['inputDigest']) == 64)
        ds.need(type(item['result']) is dict)


class Registry:
    def __init__(self, session_path):
        self.session_path = Path(session_path)
        self.root = Path(session_path).parent / 'auth'
        self.path = self.root / 'current.json'
        self.lockpath = self.root / 'auth.lock'

    def prepare(self):
        self.root.mkdir(exist_ok=True); ds.safe_root(self.root)

    def lock(self, *, timeout=2):
        self.prepare()
        return locked(self.lockpath, timeout=timeout)

    def load(self):
        ds.need(holds_lock(self.lockpath), 'AUTH_LOCK_REQUIRED')
        if not self.path.exists():
            ds.need(not getattr(self, 'bound_installation', None), 'SETUP_REQUIRED')
            return None, None
        raw = safe_path(self.path).read_bytes(); value = ds.decode(raw)
        validate(value)
        if getattr(self, 'bound_installation', None):
            ds.need(value['installationId'] == self.bound_installation, 'SETUP_REQUIRED')
        return value, raw

    def public(self):
        with self.lock():
            v, _ = self.load()
            return dict(revision=v['revision'] if v else 0,
                        installationId=v['installationId'] if v else None,
                        participants={pid: {k: x for k, x in p.items() if k != 'verifier'}
                                      for pid, p in v['participants'].items()} if v else {})

    def generation(self, selector, revision, operation_id=None):
        ds.uid(selector); ds.integer(revision)
        folder = self.root / 'profiles' / selector
        if operation_id is not None: ds.uid(operation_id)
        return folder / (str(revision) + ('-'+operation_id if operation_id else '') + '.dpapi')

    def _create_empty_locked(self, installation_id=None):
        ds.need(holds_lock(self.lockpath), 'AUTH_LOCK_REQUIRED')
        v = dict(schemaVersion=1, installationId=installation_id or str(uuid.uuid4()),
                 revision=0, participants={}, operations={})
        publish(self.path, v, None, validate)
        return self.load()

    def manage(self, expected_revision, operation_id, changes, *, code_mode=False):
        """Private native host only; one atomic batch, never a tool operation."""
        ds.uid(operation_id); ds.integer(expected_revision, 0)
        ds.need(type(changes) is list and 0 < len(changes) <= 20)
        request = ds.digest(dict(changes=changes, codeMode=True) if code_mode else dict(changes=changes))
        with self.lock():
            v, raw = self.load()
            if v and operation_id in v['operations']:
                op = v['operations'][operation_id]
                ds.need(op['inputDigest'] == request, 'OPERATION_CONFLICT')
                return copy.deepcopy(op['result'])
            ds.need((v['revision'] if v else 0) == expected_revision, 'AUTH_STALE')
            if v is None:
                # Persist only installation identity; no participant is active yet.
                ds.need(not getattr(self, 'bound_installation', None), 'SETUP_REQUIRED')
                v, raw = self._create_empty_locked()
            v = copy.deepcopy(v)
            if v['schemaVersion'] == 1:
                backup = self.root / 'schema-v1.backup'
                if raw is not None and not backup.exists():
                    with backup.open('xb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
                v['schemaVersion'] = 2
                for item in v['participants'].values(): item['credentialMode'] = 'profile'
            before_metadata={pid:{k:x for k,x in p.items() if k!='verifier'} for pid,p in v['participants'].items()}
            changed = []
            for index, change in enumerate(changes):
                ds.exact(change, ('action', 'participantId', 'expectedAuthorizationRevision',
                                  'name', 'role', 'connection', 'nonContribution', 'sourceRefs', 'replaces'))
                action = change['action']; pid = change['participantId']
                ds.need(action in ('enroll', 'rotate', 'reassign', 'revoke', 'rename'))
                if action == 'enroll':
                    ds.need(pid is None and change['expectedAuthorizationRevision'] == 0)
                    pid = _retry_id(v['installationId'], operation_id + ':' + str(index))
                    p = dict(selector=_retry_id(pid, 'profile'), authorizationRevision=0,
                                                      credentialRevision=0, status='active', replaces=change['replaces'], credentialMode='code' if code_mode else 'profile')
                else:
                    ds.need(pid in v['participants'], 'UNKNOWN_PARTICIPANT')
                    p = copy.deepcopy(v['participants'][pid])
                    ds.need(p['authorizationRevision'] == change['expectedAuthorizationRevision'], 'AUTH_STALE')
                    ds.need(change['replaces'] in (None,p['replaces']), 'REPLACEMENT_IMMUTABLE')
                for k in ('name', 'connection', 'nonContribution'): ds.text(change[k], empty=(k == 'nonContribution'))
                ds.need(bool(change['name'].strip()) and bool(change['connection'].strip()))
                ds.need(change['role'] in ROLES and type(change['sourceRefs']) is list)
                if action not in ('enroll', 'reassign'): ds.need(change['role'] == p['role'], 'ROLE_CHANGE_REQUIRED')
                if action == 'rename': ds.need(p['status'] == 'active', 'CREDENTIAL_REVOKED')
                p.update({k: copy.deepcopy(change[k]) for k in ('name', 'role', 'connection', 'nonContribution', 'sourceRefs')})
                p['authorizationRevision'] += 1
                if action == 'revoke':
                    p['status'] = 'revoked'
                elif action != 'rename':
                    if code_mode: p['credentialMode'] = 'code'
                    p['credentialRevision'] += 1; p['status'] = 'active'
                    p['generationOperationId'] = operation_id
                    gen = self.generation(p['selector'], p['credentialRevision'],operation_id)
                    gen.parent.mkdir(parents=True, exist_ok=True); ds.safe_root(gen.parent)
                    if gen.exists():
                        payload = ds.decode(_crypt(safe_path(gen).read_bytes(), True))
                        ds.need(payload.get('installationId') == v['installationId'] and payload.get('participantId') == pid and
                                payload.get('credentialRevision') == p['credentialRevision'] and payload.get('operationId') == operation_id and
                                payload.get('inputDigest') == request, 'CREDENTIAL_GENERATION_CONFLICT')
                        secret = bytes.fromhex(payload['secret'])
                    else:
                        secret = secrets.token_bytes(32)
                        payload = ds.encode(dict(installationId=v['installationId'], participantId=pid,
                            credentialRevision=p['credentialRevision'], secret=secret.hex(), operationId=operation_id, inputDigest=request))
                        encrypted = _crypt(payload)
                        ds.need(_crypt(encrypted, True) == payload, 'CREDENTIAL_STORAGE_UNAVAILABLE')
                        with safe_path(gen).open('xb') as f:
                            check_handle(gen, f)
                            f.write(encrypted); f.flush(); os.fsync(f.fileno())
                    p['verifier'] = hashlib.sha256(secret).hexdigest()
                if action == 'enroll' and change['replaces'] is not None:
                    prior = v['participants'].get(change['replaces'])
                    ds.need(action == 'enroll' and prior is not None, 'UNKNOWN_PARTICIPANT')
                    prior['status'] = 'revoked'; prior['authorizationRevision'] += 1
                v['participants'][pid] = p
                changed.append(dict(participantId=pid, selector=p['selector'], role=p['role'],
                                    authorizationRevision=p['authorizationRevision'], status=p['status']))
            v['revision'] += 1
            result = dict(revision=v['revision'], participants=changed)
            after_metadata={pid:{k:x for k,x in p.items() if k!='verifier'} for pid,p in v['participants'].items()}
            affected={pid for pid in before_metadata.keys()|after_metadata.keys() if before_metadata.get(pid)!=after_metadata.get(pid)}
            v['operations'][operation_id] = dict(inputDigest=request, result=result,
                metadata={pid:dict(before=before_metadata.get(pid),after=after_metadata.get(pid)) for pid in sorted(affected)})
            publish(self.path, v, raw, validate)
            return result

    def connect(self, selector, expected_role):
        ds.uid(selector); ds.need(expected_role in ROLES, 'ROLE_REQUIRED')
        with self.lock():
            v, _ = self.load(); ds.need(v is not None, 'UNREGISTERED')
            found = [(pid, p) for pid, p in v['participants'].items() if p['selector'] == selector]
            ds.need(len(found) == 1, 'UNREGISTERED'); pid, p = found[0]
            ds.need(p.get('credentialMode', 'profile') == 'profile', 'PROFILE_MIGRATED_USE_ROLE_CODE')
            ds.need(p['status'] == 'active' and p['role'] == expected_role, 'CREDENTIAL_REVOKED_OR_ROLE_CHANGED')
            data = ds.decode(_crypt(safe_path(self.generation(selector, p['credentialRevision'],p.get('generationOperationId'))).read_bytes(), True))
            ds.exact(data, ('installationId', 'participantId', 'credentialRevision', 'secret', 'operationId', 'inputDigest'))
            ds.need(data['installationId'] == v['installationId'] and data['participantId'] == pid and
                    data['credentialRevision'] == p['credentialRevision'], 'CREDENTIAL_MISMATCH')
            try: secret = bytes.fromhex(data['secret'])
            except (ValueError, TypeError): raise ds.DraftError('CREDENTIAL_MISMATCH') from None
            context = Connection(v['installationId'], pid, selector, p['role'], p['authorizationRevision'], p['credentialRevision'], secret)
            self.verify(context)
            return context

    def verify(self, context, operation=None):
        ds.need(type(context) is Connection, 'UNAUTHENTICATED')
        v, _ = self.load(); ds.need(v is not None and v['installationId'] == context.installation, 'UNREGISTERED')
        p = v['participants'].get(context.participant)
        ds.need(p is not None and p['status'] == 'active' and p['selector'] == context.selector and
                p['role'] == context.role and p['credentialRevision'] == context.credential_revision and
                p['authorizationRevision'] == context.authorization_revision and
                p.get('credentialMode', 'profile') == context.credential_mode and len(context.secret) == 32 and
                hmac.compare_digest(p['verifier'], hashlib.sha256(context.secret).hexdigest()), 'CREDENTIAL_STALE')
        if operation == 'plan_delta_preview':
            ds.need(p['role'] == 'author', 'ROLE_DENIED')
        if operation in COMMON_WRITES:
            ds.need(common_allowed(p['role'],operation), 'ROLE_DENIED')
        elif operation in WRITES:
            ds.need(operation in PRE_WRITES[p['role']] | PLAN_WRITES[p['role']] | DESIGN_WRITES[p['role']] | IMPLEMENTATION_WRITES[p['role']] | COMPLETION_WRITES[p['role']] | HANDOFF_WRITES | FILE_WRITES, 'ROLE_DENIED')
        return context.provenance()

    def authenticate_code(self, role_code, expected_role, context_ref):
        """Caller holds auth lock through route read and effect; no shared role cache."""
        ds.need(holds_lock(self.lockpath), 'AUTH_LOCK_REQUIRED')
        ds.need(expected_role in ROLES, 'ROLE_MISMATCH'); ds.uid(context_ref)
        prefix = dict(strategy='S-', author='A-', reviewer='R-')[expected_role]
        ds.need(type(role_code) is str and len(role_code) == 45 and role_code.startswith(prefix), 'ROLE_MISMATCH')
        try:
            secret = base64.b64decode(role_code[2:] + '=', altchars=b'-_', validate=True)
        except (ValueError, TypeError): raise ds.DraftError('INVALID_ROLE_CODE') from None
        ds.need(len(secret) == 32 and base64.urlsafe_b64encode(secret).decode().rstrip('=') == role_code[2:], 'INVALID_ROLE_CODE')
        v, _ = self.load(); ds.need(v is not None, 'UNREGISTERED')
        fingerprint = hashlib.sha256(secret).hexdigest()
        matches = [(pid, p) for pid, p in v['participants'].items()
                   if p['status'] == 'active' and p['role'] == expected_role and p.get('credentialMode') == 'code'
                   and hmac.compare_digest(p['verifier'], fingerprint)]
        ds.need(len(matches) == 1, 'CREDENTIAL_STALE')
        pid, p = matches[0]; ds.need(pid == context_ref, 'CONTEXT_MISMATCH')
        connection = Connection(v['installationId'], pid, p['selector'], p['role'],
                                p['authorizationRevision'], p['credentialRevision'], secret, 'code')
        self.verify(connection)
        return connection

    def _native_role_code(self, participant_id, *, expected_authorization=None, expected_credential=None):
        """Private native clipboard only. Never return this through MCP or renderer."""
        with nullcontext() if holds_lock(self.lockpath) else self.lock():
            v, _ = self.load(); ds.need(v is not None, 'UNREGISTERED')
            p = v['participants'].get(participant_id)
            ds.need(p is not None and p['status'] == 'active' and p.get('credentialMode') == 'code', 'ROLE_CODE_REQUIRED')
            if expected_authorization is not None:
                ds.need(p['authorizationRevision'] == expected_authorization and
                        p['credentialRevision'] == expected_credential, 'AUTH_STALE')
            data = ds.decode(_crypt(safe_path(self.generation(p['selector'],p['credentialRevision'],p.get('generationOperationId'))).read_bytes(), True))
            secret = bytes.fromhex(data['secret'])
            ds.need(data['installationId'] == v['installationId'] and data['participantId'] == participant_id and
                    data['credentialRevision'] == p['credentialRevision'], 'CREDENTIAL_MISMATCH')
            connection = Connection(v['installationId'], participant_id, p['selector'], p['role'],
                                    p['authorizationRevision'], p['credentialRevision'], secret, 'code')
            self.verify(connection)
            code = dict(strategy='S-',author='A-',reviewer='R-')[p['role']] + base64.urlsafe_b64encode(secret).decode().rstrip('=')
            return code, dict(p)

    def copy_provider_code(self, participant_id, **expected):
        from .project_clipboard import copy_text
        with self.lock():
            code, _ = self._native_role_code(participant_id, **expected)
            copy_text(code)
        return dict(ok=True, copied=True)

    def muse_instruction(self, participant_id):
        from .project_guide import PENDING
        with self.lock():
            v, _ = self.load(); ds.need(v is not None, 'UNREGISTERED')
            p = v['participants'].get(participant_id)
            ds.need(p is not None and p['status'] == 'active' and p.get('credentialMode') == 'code', 'ROLE_CODE_REQUIRED')
            return ('Core role='+p['role']+', contextRef='+participant_id+'. One conversation, one participant. '
                    'Copying this guide does not configure or authenticate a connection. Reuse valid HTTPS and provider settings. Only configure missing or mismatched settings; start shared HTTPS only if stopped. Read the https section of kmad_read_connection_guide for the current UI sequence and its child sections when needed. '
                    'Use the registered connector with its secret header. Never put a code or auth JSON in this chat or tool arguments. '
                    'Read tools/list, kmad_connection_check and kmad_draft_list; compare role, context, Project and Outcome with the Operator. '
                    'Keep this connection as stages advance. For a role change, the Operator connects a new AI in the new role and starts a new conversation, then revokes the old role if no longer needed. Preserve contribution history; a new registration does not establish independence. '
                    + PENDING + ' Do not automatically resend writes.')

    def role_instruction(self, participant_id):
        """Private native clipboard only. Never return through MCP or renderer."""
        code, p = self._native_role_code(participant_id)
        return ('Use kmad_connection_check with auth=' + ds.encode(dict(roleCode=code, expectedRole=p['role'], contextRef=participant_id)).decode()
                + '. Verify role, Project and Outcome before work. Require bridge.authorizationContract=per-call-role-code-v1 and fresh auth-required tools/list. Reuse a valid connection; routine app restart and PID checks are not required. Only for an old-binary migration or a diagnosed target/transport problem, use the actual client refresh procedure and verify old bridge termination before protected work; PID/startTime are diagnostic, not authority. Attach this auth to every protected call. '
                + 'One conversation, one role: stop if asked to switch role/context. Do not repeat the code in replies. '
                + 'Read the current connection and development guide sections and Project state through MCP before guiding. Give the current meaningful step, verified path and sign of success. Keep later instructions out of chat and ask only for Operator decisions or blockers. Preserve known contribution and source history. '
                + 'BUSY before execution: retry same operation/input/expected at 250/500/1000ms, maximum 3 retries. '
                + 'Transport loss or COMMIT_UNKNOWN: read back exact operation, never invent a new operationId. '
                + 'New conversation: reuse this instruction and exact work references; no new registration or MCP setup.'
                + (' コード調査にはSource Scan（inventory／rgテキスト検索／ast-grep構文検索）が使えます。入口・書込み元・参照先・権限効果の横断調査で、重要なコード根拠を残すときはhost経路を優先検討してください。通常shellの読取だけではK-MADのhost観測になりません。'
                   '使い方は kmad_read_matrix_guide({section:"plan/source-scan"}) の「Source Scan：使いどころ」、入口は kmad_plan_source_scan。軽微な確認への使用は必須ではなく、現在の役割・Projectの許可範囲に従います。'
                   'ツール検索や一覧に入口が見えなければ古いclient processの可能性があります。既存の再起動と新しいtools/listの手順で確認し、shell結果をhost観測として扱わないでください。'
                   if p['role'] in ('author', 'reviewer') else ''))
