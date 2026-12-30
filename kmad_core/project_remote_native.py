"""Native-only nonsecret endpoint settings and explicit loopback lifecycle."""
import logging
import socket
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import draft_store as ds
from .project_document import locked, publish, safe_path
from .project_participants import Registry
from .project_remote_http import RemoteHTTP, validate_binding


def validate_settings(value):
    ds.need(type(value) is dict and type(value.get('version')) is int and value['version'] in (1, 2, 3), 'INVALID_INPUT')
    keys = ('version', 'bindings') if value['version'] == 1 else ('version', 'revision', 'autoStart', 'bindings')
    ds.exact(value, keys + (('restoreState', 'desiredRunning') if value['version'] == 3 else ()))
    if value['version'] >= 2:
        ds.integer(value['revision'], 0); ds.need(type(value['autoStart']) is bool, 'INVALID_INPUT')
    if value['version'] == 3:
        ds.need(type(value['restoreState']) is bool and type(value['desiredRunning']) is bool, 'INVALID_INPUT')
        ds.need(not (value['autoStart'] and value['restoreState']) and
                (value['restoreState'] or not value['desiredRunning']), 'INVALID_INPUT')
    ds.need(type(value['bindings']) is list and len(value['bindings']) <= 32, 'INVALID_INPUT')
    for row in value['bindings']: validate_binding(row)
    ds.need(len({v['bindingId'] for v in value['bindings']}) == len(value['bindings']), 'INVALID_INPUT')
    ds.need(len({v['port'] for v in value['bindings']}) <= 1, 'INVALID_INPUT')


class NativeRemote:
    def __init__(self, path, paths):
        self.path, self.paths = path, paths
        self.settings = Path(path).parent / 'remote-bindings.json'
        self.lockpath = Path(path).parent / 'remote-bindings.lock'
        self.server = self.thread = None
        self.app = None
        self.stopping = False
        self.failure = None
        self.failed_binding = None
        self.runtime_revision = 0
        self._runtime_lock = threading.RLock()
        self._runtime_state = (False, False, False, None)

    def load(self):
        path = safe_path(self.settings)
        raw = path.read_bytes() if path.exists() else None
        value = ds.decode(raw) if raw else dict(version=1, bindings=[])
        validate_settings(value)
        if value['version'] == 1: value = dict(version=2, revision=0, autoStart=False, bindings=value['bindings'])
        if value['version'] == 2: value = dict(value, version=3, restoreState=False, desiredRunning=False)
        return value, raw

    def active_workers(self):
        return self.app.service.active_workers() if self.app else 0

    def is_alive(self):
        return bool(self.thread and self.thread.is_alive()) or bool(self.active_workers())

    def _expected(self, value, revision):
        ds.integer(revision, 0)
        ds.need(value['revision'] == revision, 'STALE')

    def _publish(self, value, raw):
        value['revision'] += 1
        publish(self.settings, value, raw, validate_settings)

    def _observe(self):
        # Unexpected listener loss invalidates consent (D10-n1). During our own
        # stop, listener exit is drain progress, not a new lifecycle operation.
        # stop/start admission and final drain completion still advance revision.
        live = self.is_alive()
        if self.stopping and not live: self.stopping = False
        running = bool(live and self.server and self.server.started and not self.stopping)
        state = (bool(self.thread and self.thread.is_alive()) and not self.stopping, running, self.stopping, self.failure)
        if state != self._runtime_state:
            self.runtime_revision += 1
            self._runtime_state = state
        return running

    @contextmanager
    def _guard(self, revision=None, registry_revision=None, runtime_revision=None):
        ds.need((registry_revision is None) == (runtime_revision is None), 'INVALID_INPUT')
        with self._runtime_lock:
            self._observe()
            registry = Registry(self.path)
            with registry.lock(), locked(self.lockpath):
                auth, _ = registry.load()
                value, raw = self.load()
                if revision is not None: self._expected(value, revision)
                if registry_revision is not None:
                    ds.integer(registry_revision, 0); ds.integer(runtime_revision, 0)
                    ds.need(auth is not None and auth['revision'] == registry_revision and
                            self.runtime_revision == runtime_revision, 'STALE')
                yield auth, value, raw

    def snapshot(self):
        with self._runtime_lock:
            running = self._observe()
            result = dict(ok=True, running=running, stopping=self.stopping, activeWorkers=self.active_workers(),
                        state='stopping' if self.stopping else 'running' if running else 'failed' if self.failure else 'stopped',
                        reason=self.failure, failedBindingId=self.failed_binding,
                        runtimeRevision=self.runtime_revision)
            try:
                with locked(self.lockpath): value, _ = self.load()
            except Exception:
                return dict(result, settingsAvailable=False, settingsError='REMOTE_SETTINGS_UNAVAILABLE')
            return dict(result, settingsAvailable=True, revision=value['revision'], autoStart=value['autoStart'],
                        restoreState=value['restoreState'], desiredRunning=value['desiredRunning'], bindings=value['bindings'])

    def set_autostart(self, revision, enabled):
        ds.need(type(enabled) is bool, 'INVALID_INPUT')
        with self._runtime_lock:
            with self._guard(revision) as (_, value, raw):
                value.update(autoStart=enabled, restoreState=False, desiredRunning=False)
                self._publish(value, raw)
            return self.snapshot()

    def set_restore(self, revision, registry_revision, runtime_revision, enabled):
        ds.need(type(enabled) is bool, 'INVALID_INPUT')
        with self._runtime_lock:
            with self._guard(revision, registry_revision, runtime_revision) as (_, value, raw):
                running = self._observe()
                if enabled:
                    ds.need(not self.stopping and not self.failure and (running or not self.is_alive()),
                            'REMOTE_STATE_UNAVAILABLE')
                value.update(autoStart=False, restoreState=enabled, desiredRunning=bool(enabled and running))
                self._publish(value, raw)
            return self.snapshot()

    def remove(self, binding_id, revision, registry_revision=None, runtime_revision=None, *, retired_participant=None):
        ds.uid(binding_id)
        if retired_participant is not None:
            ds.uid(retired_participant)
            ds.need(registry_revision is not None and runtime_revision is not None, 'INVALID_INPUT')
        with self._runtime_lock:
            with self._guard(revision, registry_revision, runtime_revision) as (auth, value, raw):
                ds.need(not self.stopping and not self.is_alive(), 'STOP_REMOTE_FIRST')
                binding = next((b for b in value['bindings'] if b['bindingId'] == binding_id), None)
                ds.need(binding is not None, 'UNKNOWN_BINDING')
                if retired_participant is not None:
                    participant = auth['participants'].get(retired_participant)
                    ds.need(participant and participant['status'] == 'revoked' and
                            binding['participantId'] == retired_participant and
                            binding['installationId'] == auth['installationId'], 'AUTH_STALE')
                value['bindings'] = [b for b in value['bindings'] if b['bindingId'] != binding_id]
                self._publish(value, raw)
            return self.snapshot()

    def autostart(self):
        try:
            with self._runtime_lock:
                with locked(self.lockpath): value, _ = self.load()
                if value['autoStart'] or value['restoreState'] and value['desiredRunning']:
                    self.start(value['revision'], preserve_intent=True)
        except Exception:
            # Optional HTTPS setup must not prevent the native Core from opening.
            if not self.failure: self.failure = 'REMOTE_SETUP_REQUIRED'

    def save(self, participant_id, hostname, header, revision, registry_revision=None, runtime_revision=None):
        with self._guard(revision, registry_revision, runtime_revision) as (auth, value, raw):
            ds.need(not self.is_alive(), 'STOP_REMOTE_FIRST')
            ds.need(auth is not None, 'UNREGISTERED')
            p = auth['participants'].get(participant_id)
            ds.need(p is not None and p['status'] == 'active' and p.get('credentialMode') == 'code', 'ROLE_CODE_REQUIRED')
            previous = next((x for x in value['bindings'] if x['participantId'] == participant_id), None)
            bid = previous['bindingId'] if previous else str(uuid.uuid4())
            if value['bindings']: port = value['bindings'][0]['port']
            else:
                with socket.socket() as probe:
                    probe.bind(('127.0.0.1', 0)); port = probe.getsockname()[1]
            row = validate_binding(dict(bindingId=bid, installationId=auth['installationId'],
                participantId=participant_id, expectedRole=p['role'], credentialRevision=p['credentialRevision'],
                path='/kmad/mcp/'+bid, host=hostname, port=port, header=header))
            value['bindings'] = [x for x in value['bindings'] if x['bindingId'] != bid]+[row]
            self._publish(value, raw)
        return dict(ok=True, binding=row, revision=value['revision'])

    def start(self, revision=None, registry_revision=None, runtime_revision=None, *, preserve_intent=False):
        with self._runtime_lock:
            # File locks end before boot/wait. This mutex reserves lifecycle admission.
            with self._guard(revision, registry_revision, runtime_revision) as (auth, settings, raw):
                ds.need(not self.is_alive(), 'REMOTE_ALREADY_RUNNING')
                try: self._validate_start(auth, settings)
                except ds.DraftError as exc:
                    self.failure = exc.code
                    self._observe()
                    raise
                if not preserve_intent and settings['restoreState'] and not settings['desiredRunning']:
                    settings['desiredRunning'] = True
                    self._publish(settings, raw)
                self.runtime_revision += 1
                self.stopping = False
                self.failure = self.failed_binding = None
            try: return self._start(settings)
            except Exception as exc:
                self.failure = exc.code if isinstance(exc, ds.DraftError) else 'REMOTE_START_FAILED'
                if self.server: self.server.should_exit = True
                if self.thread: self.thread.join(timeout=1)
                self.stopping = self.is_alive()
                self._observe()
                raise ds.DraftError(self.failure) from None

    def _validate_start(self, auth, settings):
        ds.need(bool(settings['bindings']), 'SETUP_REQUIRED')
        ds.need(auth is not None, 'UNREGISTERED')
        for b in settings['bindings']:
            p = auth['participants'].get(b['participantId'])
            valid = p is not None and p['status'] == 'active' and (
                    auth['installationId'] == b['installationId'] and p['role'] == b['expectedRole'] and
                    p['credentialRevision'] == b['credentialRevision'])
            if not valid: self.failed_binding = b['bindingId']
            ds.need(valid, 'CREDENTIAL_STALE')

    def _start(self, settings):
        import uvicorn
        app = RemoteHTTP(self.path, self.paths, settings['bindings'])
        self.app = app
        # SDK log records/tracebacks may contain request values. This native
        # entry exposes only fixed status codes, never request/access logs.
        for name in ('mcp', 'uvicorn', 'uvicorn.error', 'uvicorn.access'):
            logger = logging.getLogger(name)
            logger.handlers = [logging.NullHandler()]; logger.propagate = False
        config = uvicorn.Config(app, host='127.0.0.1', port=settings['bindings'][0]['port'],
            access_log=False, log_config=None, lifespan='on', timeout_graceful_shutdown=35)
        self.server = uvicorn.Server(config)
        def run():
            try: self.server.run()
            except (Exception, SystemExit): pass  # Fixed native status below.
        self.thread = threading.Thread(target=run, daemon=True, name='kmad-remote-loopback')
        self.thread.start()
        until = time.monotonic()+5
        while not self.server.started and self.thread.is_alive() and time.monotonic() < until:
            time.sleep(.02)
        ds.need(self.thread.is_alive() and self.server.started, 'REMOTE_START_FAILED')
        return self.snapshot()

    def stop(self, revision=None, registry_revision=None, runtime_revision=None, *, preserve_intent=False):
        with self._runtime_lock:
            saved, error = None, None
            def save_intent(value, raw):
                if not preserve_intent and value['restoreState']:
                    if value['desiredRunning']:
                        value['desiredRunning'] = False
                        self._publish(value, raw)
                    return True
                return None
            if revision is not None or registry_revision is not None or runtime_revision is not None:
                # Target-bound retirement keeps its original CAS. Never fall back
                # to an unconditional stop on a stale consent.
                with self._guard(revision, registry_revision, runtime_revision) as (_, value, raw):
                    try: saved = save_intent(value, raw)
                    except Exception: saved, error = False, 'REMOTE_INTENT_SAVE_FAILED'
            elif not preserve_intent:
                try:
                    with locked(self.lockpath):
                        value, raw = self.load()
                        saved = save_intent(value, raw)
                except Exception:
                    saved, error = False, 'REMOTE_INTENT_SAVE_FAILED'
            # Explicit stop and shutdown do not depend on readable settings or
            # Registry. Persistence failure must not prevent stopping reception.
            self.runtime_revision += 1
            self.stopping = self.is_alive()
            if self.server: self.server.should_exit = True
            self._observe()
            # Waiting never holds Registry/settings locks.
            if self.thread: self.thread.join(timeout=1)
            return dict(**self.snapshot(), credentialRevoked=False, intentSaved=saved, intentError=error)
