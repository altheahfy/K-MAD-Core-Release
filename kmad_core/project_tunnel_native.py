"""Native-only Tunnel settings, secret store and owned process lifecycle."""
import base64
import hashlib
import http.client
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

from . import draft_store as ds
from .project_document import locked, publish, safe_path
from .project_participants import Registry, _crypt
from .project_tunnel_windows import JobProcess, Lease, external_tunnels, private_directory

CLIENT_SHA256 = 'e0b2f25d08f24a4ddb7a04f3d43b62f88d4b18a5b20f2e478295cd8f353f21e5'
PROVIDER = 'openai-secure-tunnel'
RETRY_DELAYS = (1, 5, 15)
REASONS = frozenset(('TUNNEL_CONFLICT', 'TUNNEL_CONFLICT_UNKNOWN', 'TUNNEL_KEY_REQUIRED',
    'TUNNEL_AUTH_REJECTED', 'TUNNEL_CLIENT_MISMATCH', 'TUNNEL_STORAGE_FAILED', 'TUNNEL_RETRY_EXHAUSTED',
    'TUNNEL_SETUP_REQUIRED', 'TUNNEL_JOB_FAILED', 'TUNNEL_START_FAILED', 'TUNNEL_HEALTH_UNCONFIRMED',
    'TUNNEL_STOP_FAILED', 'UNREGISTERED'))


def settings_valid(s):
    ds.exact(s, ('schemaVersion', 'installationId', 'provider', 'tunnelId', 'clientPath',
                 'clientSha256', 'autoStart', 'revision'))
    ds.need(type(s['schemaVersion']) is int and s['schemaVersion'] == 1, 'TUNNEL_SETUP_REQUIRED')
    ds.uid(s['installationId']); ds.integer(s['revision'], 0)
    ds.need(s['provider'] == PROVIDER and type(s['autoStart']) is bool, 'TUNNEL_SETUP_REQUIRED')
    ds.need(type(s['tunnelId']) is str and re.fullmatch(r'tunnel_(?:[a-z0-9]{4}_)?[a-z0-9]{32}', s['tunnelId']), 'TUNNEL_SETUP_REQUIRED')
    ds.need(type(s['clientPath']) is str and len(s['clientPath']) <= 32760 and Path(s['clientPath']).is_absolute(), 'TUNNEL_SETUP_REQUIRED')
    ds.need(s['clientSha256'] == CLIENT_SHA256, 'TUNNEL_CLIENT_MISMATCH')


def envelope_valid(v):
    ds.exact(v, ('settings', 'protectedKey'))
    settings_valid(v['settings'])
    ds.need(v['protectedKey'] is None or type(v['protectedKey']) is str and len(v['protectedKey']) <= 32768,
            'TUNNEL_STORAGE_FAILED')


class TunnelStore:
    def __init__(self, session, paths, *, crypt=_crypt, secure=private_directory):
        self.session = Path(session); self.paths = paths; self.crypt = crypt; self.secure = secure
        self.root = self.session.parent / 'remote-tunnel'
        self.file = self.root / 'settings.json'; self.lockpath = self.root / 'settings.lock'

    def identity(self):
        value = Registry(self.session).public()
        ds.need(value['installationId'], 'UNREGISTERED')
        return value['installationId']

    def prepare(self):
        self.paths.validate(self.session); self.paths.check_path(self.root)
        self.secure(self.root)

    def load(self):
        p = safe_path(self.file)
        if not p.exists(): return None, None
        ds.need(p.stat().st_size <= 65536, 'TUNNEL_STORAGE_FAILED')
        raw = p.read_bytes(); v = ds.decode(raw, 65536); envelope_valid(v)
        ds.need(v['settings']['installationId'] == self.identity(), 'TUNNEL_SETUP_REQUIRED')
        return v, raw

    def snapshot(self):
        self.paths.validate(self.session)
        if not self.root.exists(): return dict(settings=None, keyPresent=False, revision=0)
        with self.paths.guard(), locked(self.lockpath):
            v, _ = self.load()
        return dict(settings=v['settings'] if v else None, keyPresent=bool(v and v['protectedKey']),
                    revision=v['settings']['revision'] if v else 0)

    def save(self, args):
        ds.exact(args, ('revision', 'tunnelId', 'clientPath', 'autoStart', 'key'))
        ds.integer(args['revision'], 0)
        ds.need(type(args['key']) is str and len(args['key']) <= 8192, 'INVALID_INPUT')
        key = args['key']
        ds.need(not key or all(33 <= ord(c) <= 126 for c in key), 'TUNNEL_KEY_REQUIRED')
        ds.need(not key or key[0] not in '\"\'' and key[-1] not in '\"\'', 'TUNNEL_KEY_REQUIRED')
        self.prepare()
        with self.paths.guard(), locked(self.lockpath):
            old, raw = self.load(); revision = old['settings']['revision'] if old else 0
            ds.need(args['revision'] == revision, 'STALE')
            s = dict(schemaVersion=1, installationId=self.identity(), provider=PROVIDER,
                     tunnelId=args['tunnelId'], clientPath=args['clientPath'], clientSha256=CLIENT_SHA256,
                     autoStart=args['autoStart'], revision=revision+1)
            settings_valid(s); verify_client(s)
            if key:
                payload = dict(schemaVersion=1, installationId=s['installationId'], provider=PROVIDER,
                               tunnelId=s['tunnelId'], key=key)
                protected = base64.b64encode(self.crypt(ds.encode(payload))).decode('ascii')
            else:
                ds.need(old and old['settings']['tunnelId'] == s['tunnelId'] and old['protectedKey'], 'TUNNEL_KEY_REQUIRED')
                protected = old['protectedKey']
            # One atomic envelope prevents cross-file half commits. Only the
            # settings projection is returned through native IPC.
            publish(self.file, dict(settings=s, protectedKey=protected), raw, envelope_valid)
        return self.snapshot()

    def secret(self):
        with self.paths.guard(), locked(self.lockpath):
            v, _ = self.load(); ds.need(v and v['protectedKey'], 'TUNNEL_KEY_REQUIRED')
            try:
                p = ds.decode(self.crypt(base64.b64decode(v['protectedKey'], validate=True), decrypt=True))
                ds.exact(p, ('schemaVersion', 'installationId', 'provider', 'tunnelId', 'key'))
                ds.need(all(p[k] == v['settings'][k] for k in ('schemaVersion', 'installationId', 'provider', 'tunnelId')), 'TUNNEL_KEY_REQUIRED')
                ds.need(type(p['key']) is str and 0 < len(p['key']) <= 8192 and all(33 <= ord(c) <= 126 for c in p['key']), 'TUNNEL_KEY_REQUIRED')
            except (OSError, ValueError, TypeError):
                raise ds.DraftError('TUNNEL_KEY_REQUIRED') from None
            return v['settings'], p['key']

    def delete(self, revision):
        with self.paths.guard(), locked(self.lockpath):
            v, raw = self.load(); ds.need(v and v['settings']['revision'] == revision, 'STALE')
            v['settings'].update(autoStart=False, revision=revision+1); v['protectedKey'] = None
            publish(self.file, v, raw, envelope_valid)

    def autostart_setting(self, revision, enabled):
        ds.integer(revision, 0); ds.need(type(enabled) is bool, 'INVALID_INPUT')
        with self.paths.guard(), locked(self.lockpath):
            v, raw = self.load(); ds.need(v and v['settings']['revision'] == revision, 'STALE')
            ds.need(not enabled or v['protectedKey'], 'TUNNEL_KEY_REQUIRED')
            v['settings'].update(autoStart=enabled, revision=revision+1)
            publish(self.file, v, raw, envelope_valid)


def verify_client(s):
    p = safe_path(Path(s['clientPath']))
    ds.need(p.is_file() and p.name.lower() == 'tunnel-client.exe', 'TUNNEL_CLIENT_MISMATCH')
    with p.open('rb') as f: digest = hashlib.file_digest(f, 'sha256').hexdigest()
    ds.need(digest == CLIENT_SHA256 == s['clientSha256'], 'TUNNEL_CLIENT_MISMATCH')


def launch_spec(s, key, session, health_file):
    core = Path(__file__).resolve().parent.parent
    # The client's inner command parser consumes backslashes as escapes.
    # Keep Windows paths slash-normalized before quoting this nested command.
    command = subprocess.list2cmdline([Path(sys.executable).resolve().as_posix(), '-I', '-B',
        (core/'kmad_core/project_bridge.py').as_posix(), '--project-session', Path(session).as_posix(), '--remote-o1-o9'])
    env = {k:os.environ[k] for k in ('SystemRoot', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA') if k in os.environ}
    env['PATH'] = str(Path(sys.executable).parent)+os.pathsep+str(Path(env.get('SystemRoot', 'C:/Windows'))/'System32')
    env['CONTROL_PLANE_API_KEY'] = key
    argv = [s['clientPath'], 'run', '--config', str(health_file.parent/'config.yml'),
        '--profile-dir', str(health_file.parent), '--control-plane.base-url', 'https://api.openai.com',
        '--control-plane.tunnel-id', s['tunnelId'], '--control-plane.api-key', 'env:CONTROL_PLANE_API_KEY',
        '--control-plane.poll-channel', 'main', '--mcp.command', command,
        '--mcp.max-concurrent-requests', '1', '--mcp.stdio-failure-policy', 'exit',
        '--mcp.stdio-send-initialized-notification', '--mcp.connection-max-ttl', '30m',
        '--health.listen-addr', '127.0.0.1:0', '--health.url-file', str(health_file),
        '--health.show-details=false', '--open-web-ui=false', '--admin-ui.log-buffer-events', '1',
        '--log.level', 'warn', '--log.format', 'json']
    return argv, env, core


def health_ready(run):
    # Fresh owned run and still-live process are prerequisites, not identity
    # inferred from an arbitrary user-supplied URL or a persisted old PID.
    if run.process.poll() is not None: return False
    p = safe_path(run.health_file)
    if not p.exists() or p.stat().st_size > 200: return False
    url = p.read_text(encoding='utf-8').strip()
    m = re.fullmatch(r'http://127\.0\.0\.1:([0-9]{1,5})', url)
    if not m or not 0 < int(m[1]) < 65536: return False
    from .project_session import process_start
    if process_start(run.process.pid) != run.process.start_time: return False
    c = http.client.HTTPConnection('127.0.0.1', int(m[1]), timeout=2)
    try:
        c.request('GET', '/readyz'); response = c.getresponse()
        return response.status == 200  # no body/log/header forwarded to UI
    finally: c.close()


class _Run:
    pass


class TunnelManager:
    def __init__(self, session, paths, *, store=None, process_factory=JobProcess,
                 scanner=external_tunnels, lease_factory=Lease, clock=time.monotonic, health=health_ready):
        self.session = Path(session); self.paths = paths
        self.store = store or TunnelStore(session, paths)
        self.process_factory = process_factory; self.scanner = scanner; self.lease_factory = lease_factory
        self.clock = clock; self.health = health
        self.mutex = threading.RLock(); self.stop_event = threading.Event()
        self.thread = None; self.run = None; self.lease = None
        self.state = 'STOPPED'; self.reason = None; self.checked_at = None
        self.retry_count = 0; self.delete_revision = None; self.closed = False

    def status(self):
        with self.mutex:
            try: data = self.store.snapshot()
            except (OSError, ValueError): data = dict(settings=None, keyPresent=False, revision=0)
            p = self.run.process if self.run else None
            return dict(ok=True, **data, state=self.state, reason=self.reason, checkedAt=self.checked_at,
                        pid=p.pid if p else None, startTime=p.start_time if p else None,
                        retryCount=self.retry_count, credentialRevoked=False)

    def fail(self, reason):
        self.state = 'NEEDS_ATTENTION'
        self.reason = reason if reason in REASONS else 'TUNNEL_START_FAILED'

    def autostart(self):
        try:
            s = self.store.snapshot()
            if s['settings'] and s['settings']['autoStart']: self.start()
        except (OSError, ValueError):
            with self.mutex: self.fail('TUNNEL_SETUP_REQUIRED')

    def save(self, args):
        with self.mutex:
            ds.need(not self.thread or not self.thread.is_alive(), 'STOP_TUNNEL_FIRST')
            ds.need(not self.closed, 'TUNNEL_CLOSED')
            self.store.save(args); self.state = 'STOPPED'; self.reason = None
            return self.status()

    def start(self):
        with self.mutex:
            ds.need(not self.closed, 'TUNNEL_CLOSED')
            if self.thread and self.thread.is_alive(): return self.status()
            self.stop_event.clear(); self.delete_revision = None; self.retry_count = 0
            self.state = 'STARTING'; self.reason = None
            self.thread = threading.Thread(target=self._serve, daemon=True, name='kmad-tunnel')
            self.thread.start()
            return self.status()

    def set_autostart(self, args):
        ds.exact(args, ('revision', 'enabled'))
        with self.mutex:
            ds.need(not self.closed and self.delete_revision is None, 'TUNNEL_CLOSED')
            self.store.autostart_setting(args['revision'], args['enabled'])
            return self.status()

    def stop(self, *, delete_revision=None, closing=False):
        with self.mutex:
            if delete_revision is not None:
                ds.integer(delete_revision, 0)
                ds.need(self.store.snapshot()['revision'] == delete_revision, 'STALE')
                self.delete_revision = delete_revision
            if closing: self.closed = True
            self.stop_event.set()
            if self.thread and self.thread.is_alive(): self.state = 'STOPPING'
            else:
                self._delete(); self.state = 'STOPPED'; self.reason = None
            return self.status()

    def _delete(self):
        if self.delete_revision is not None:
            self.store.delete(self.delete_revision); self.delete_revision = None

    def close(self):
        self.stop(closing=True)
        if self.thread: self.thread.join(timeout=31)
        with self.mutex:
            if self.run: self.run.process.close()

    def _log_reader(self, run):
        try:
            with run.process.output as stream:
                for line in iter(lambda: stream.readline(8193), b''):
                    # Never retain or publish provider raw log data. Only a
                    # fixed authentication status is consumed. Bound lines.
                    if len(line) <= 8192 and re.search(rb'(?i)(?:status(?:_code|Code)?[\"\s:=]+|HTTP[^\r\n]{0,20}\s)(401|403)\b', line):
                        run.auth_rejected.set()
        except (OSError, ValueError): pass

    def _dispose(self, drain=False):
        run = self.run
        if not run: return
        try:
            run.process.terminate_root()
            until = self.clock() + (27 if drain else 0)  # leave 3 seconds to verify forced collection
            while run.process.active() and self.clock() < until: time.sleep(.05)
            if run.process.active():
                run.process.terminate_tree()
                until = time.monotonic()+3
                while run.process.active() and time.monotonic() < until: time.sleep(.02)
                ds.need(not run.process.active(), 'TUNNEL_STOP_FAILED')
        finally:
            run.process.close()
            # Do not accumulate health/runtime directories or raw logs.
            with self.paths.guard():
                if run.health_file.exists(): safe_path(run.health_file).unlink()
                config = run.health_file.parent/'config.yml'
                if config.exists(): safe_path(config).unlink()
                try: run.health_file.parent.rmdir()
                except OSError: pass
            with self.mutex: self.run = None

    def _serve(self):
        try:
            s, key = self.store.secret()
            self.lease = self.lease_factory(s['installationId']+'|'+PROVIDER+'|'+s['tunnelId'])
            while not self.stop_event.is_set():
                verify_client(s)
                ds.need(not self.scanner(s['tunnelId']), 'TUNNEL_CONFLICT')
                if self.stop_event.is_set(): break
                with self.paths.guard():
                    run_dir = self.store.root / ('run-'+uuid.uuid4().hex)
                    self.paths.check_path(run_dir); run_dir.mkdir()
                    safe_path(run_dir/'config.yml').write_text('{}\n', encoding='utf-8')
                run = _Run(); run.health_file = run_dir/'health.url'; run.auth_rejected = threading.Event()
                argv, env, cwd = launch_spec(s, key, self.session, run.health_file)
                try: run.process = self.process_factory(argv, env, cwd)
                except BaseException:
                    with self.paths.guard():
                        safe_path(run_dir/'config.yml').unlink(); run_dir.rmdir()
                    raise
                finally:
                    env.pop('CONTROL_PLANE_API_KEY', None); key = None
                with self.mutex: self.run = run
                reader = threading.Thread(target=self._log_reader, args=(run,), daemon=True)
                reader.start()
                ready_since = None
                while not self.stop_event.is_set() and run.process.poll() is None:
                    if run.auth_rejected.is_set(): raise ds.DraftError('TUNNEL_AUTH_REJECTED')
                    try:
                        with self.paths.guard(): ready = self.health(run)
                    except (OSError, ValueError, http.client.HTTPException): ready = False
                    with self.mutex:
                        if self.stop_event.is_set(): break
                        self.state = 'READY' if ready else 'RECONNECTING'
                        self.reason = None if ready else 'TUNNEL_HEALTH_UNCONFIRMED'
                        self.checked_at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
                        if ready:
                            if ready_since is None: ready_since = self.clock()
                            if self.clock()-ready_since >= 600: self.retry_count = 0
                        else: ready_since = None
                    self.stop_event.wait(5)
                if run.process.poll() is not None: reader.join(timeout=.2)
                if run.auth_rejected.is_set(): raise ds.DraftError('TUNNEL_AUTH_REJECTED')
                self._dispose(drain=self.stop_event.is_set())
                if self.stop_event.is_set(): break
                with self.mutex:
                    ds.need(self.retry_count < len(RETRY_DELAYS), 'TUNNEL_RETRY_EXHAUSTED')
                    delay = RETRY_DELAYS[self.retry_count]; self.retry_count += 1
                    self.state = 'RECONNECTING'; self.reason = None
                if self.stop_event.wait(delay): break
                # Re-open the exact native store, not the process environment.
                s, key = self.store.secret()
        except (OSError, ValueError, TypeError, http.client.HTTPException) as exc:
            with self.mutex: self.fail(getattr(exc, 'code', 'TUNNEL_START_FAILED'))
        finally:
            try: self._dispose(drain=self.stop_event.is_set())
            except (OSError, ValueError):
                with self.mutex: self.fail('TUNNEL_STOP_FAILED')
            if self.lease: self.lease.close(); self.lease = None
            with self.mutex:
                try: self._delete()
                except (OSError, ValueError): self.fail('TUNNEL_STORAGE_FAILED')
                if self.state not in ('NEEDS_ATTENTION',): self.state = 'STOPPED'; self.reason = None
