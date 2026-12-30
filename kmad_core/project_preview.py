"""Installed Windows preview state, separate from the development pair."""

import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path
import os
import sys
import uuid
from hashlib import sha256

from . import draft_store as ds
from .project_document import locked, publish, safe_path
from .project_runtime_paths import normalized


MARKER = 'preview-release.json'
SOURCE_MARKER = 'preview-source-release.json'
LAUNCHER = 'K-MAD-Core-Preview.exe'
NATIVE_READS_AND_SAFETY = frozenset((
    'preview-status', 'preview-export', 'preview-recovery', 'view', 'open', 'close', 'project-folder', 'navigation-state',
    'participants', 'participants-status', 'participants-abort', 'connection-status',
    'remote-settings', 'remote-stop', 'remote-serve-inspect', 'tunnel-settings', 'tunnel-stop',
    'tunnel-shutdown', 'tunnel-delete', 'currentness-check', 'progress-history', 'progress-detail',
    'evidence-history', 'evidence-page', 'work-read', 'work-list', 'implementation-round',
    'implementation-status', 'implementation-abort', 'completion-status', 'completion-abort',
    'plan-status', 'plan-abort', 'design-status', 'design-abort', 'decision-status', 'decision-abort',
    'recovery-preview', 'target-root-abort', 'connection-setup-inspect', 'connection-setup-recovery',
))

MCP_READS = frozenset((
    'connection_check', 'list', 'read', 'cognition', 'revision_read', 'target_read',
    'handoff_list', 'handoff_read', 'plan_read', 'design_read', 'implementation_read', 'completion_read',
    'plan_history', 'design_history', 'implementation_history', 'completion_history',
    'plan_resolve', 'design_resolve', 'implementation_resolve', 'completion_resolve',
))


def native_may_change_project(host, op, args):
    if op in NATIVE_READS_AND_SAFETY:
        return False
    if op == 'remote-binding-remove' and isinstance(args, dict) and 'retiredParticipantId' in args:
        # The native remover admits this path only for an exact revoked target while stopped.
        return False
    if op in ('participants-preview', 'participants-confirm'):
        request = args if op == 'participants-preview' else host.participant_pending
        changes = request.get('changes') if isinstance(request, dict) else None
        if isinstance(changes, list) and changes and all(
                isinstance(change, dict) and change.get('action') == 'revoke' for change in changes):
            return False
    return True


def process_image(pid):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    handle = kernel.OpenProcess(0x1000, False, pid)
    ds.need(bool(handle), 'SETUP_REQUIRED')
    try:
        name = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(name))
        ds.need(kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)), 'SETUP_REQUIRED')
        return Path(name.value)
    finally:
        kernel.CloseHandle(handle)


class PreviewInstallation:
    def __init__(self, paths, manifest, *, source=False):
        self.source = source
        if source:
            self.app_root = paths.install
            fingerprint = sha256(normalized(paths.install).encode('utf-8')).hexdigest()
            self.base = paths.home / '.kmad-core-preview-source' / fingerprint
        else:
            ds.need(paths.install.name.casefold() == 'core' and paths.install.parent.name.casefold() == 'resources',
                    'SETUP_REQUIRED')
            self.app_root = paths.install.parent.parent
            self.base = paths.home / '.kmad-core-preview'
        paths.check_path(self.app_root)
        self.identity_path = self.base / 'identity.json'
        self.release = manifest
        self.deadline = None
        if isinstance(manifest, dict) and set(manifest) == {'schemaVersion', 'expiresUtc', 'timeZone'}:
            value = manifest['expiresUtc']
            zone = manifest['timeZone']
            if manifest['schemaVersion'] == 1 and isinstance(value, str) and isinstance(zone, str) and zone:
                try:
                    self.deadline = datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
                except ValueError:
                    pass
        if source:
            ds.need(self.deadline is not None, 'SETUP_REQUIRED')

    def status(self):
        return dict(active=self.deadline is not None and datetime.now(timezone.utc) < self.deadline,
                    expiresUtc=self.release['expiresUtc'] if self.deadline else None,
                    timeZone=self.release['timeZone'] if self.deadline else None)

    def require_active(self):
        ds.need(self.status()['active'], 'PREVIEW_EXPIRED')

    @staticmethod
    def directory(paths, directory):
        paths.check_path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        paths.check_path(directory)
        ds.need(directory.is_dir(), 'SETUP_REQUIRED')

    def check_identity(self, paths, record):
        ds.exact(record, ('schemaVersion', 'installationId', 'installRoot'))
        ds.need(type(record['schemaVersion']) is int and record['schemaVersion'] == 1, 'SETUP_REQUIRED')
        ds.uid(record['installationId'])
        ds.need(record['installRoot'] == str(paths.install), 'SETUP_REQUIRED')
        paths.check_path(paths.install)

    def configure(self, paths, *, prepare=False):
        from .project_instance import read
        from .project_participants import Registry, validate

        if prepare:
            parent = process_image(os.getppid())
            launcher = (self.app_root / 'electron-matrix-viewer/node_modules/electron/dist/electron.exe'
                        if self.source else self.app_root / LAUNCHER)
            python = paths.install / ('.venv/Scripts/python.exe' if self.source else 'python/python.exe')
            ds.need(normalized(parent) == normalized(launcher) and normalized(sys.executable) == normalized(python),
                    'SETUP_REQUIRED')
            paths.native_context(self.base)
            paths.check_path(parent)
            paths.check_path(python)
            if self.source:
                self.directory(paths, self.base.parent)
            self.directory(paths, self.base)
            with paths.guard(self.base), locked(self.base / 'identity.lock'):
                if not self.identity_path.exists():
                    identity = str(uuid.uuid4())
                    state = self.base / 'instances' / identity
                    for part in ('runtime/auth', 'electron/session'):
                        self.directory(paths, state / part)
                    registry = Registry(state / 'runtime/project-session.json')
                    with registry.lock():
                        registry._create_empty_locked(identity)
                    record = dict(schemaVersion=1, installationId=identity, installRoot=str(paths.install))
                    publish(self.identity_path, record, None, lambda value: self.check_identity(paths, value))

        ds.need(self.identity_path.is_file(), 'SETUP_REQUIRED')
        record = read(paths, self.identity_path)
        self.check_identity(paths, record)
        state = self.base / 'instances' / record['installationId']
        paths.root = state / 'runtime'
        paths.user_data = state / 'electron'
        paths.session = paths.root / 'project-session.json'
        for directory in (state, paths.root, paths.root / 'auth', paths.user_data, paths.user_data / 'session'):
            paths.check_path(directory)
            ds.need(directory.is_dir(), 'SETUP_REQUIRED')
        registry = read(paths, paths.root / 'auth/current.json', 8 * 1024 * 1024)
        validate(registry)
        ds.need(registry['installationId'] == record['installationId'], 'SETUP_REQUIRED')
        paths.binding = dict(**record, slot='preview', instanceId=record['installationId'])

    def scan_tool(self, paths, pinned, name):
        from .project_instance import read, recorded

        if name == 'git':
            selection = paths.root / 'source-scan/git.json'
            ds.need(selection.is_file(), 'SCAN_TOOL_UNAVAILABLE')
            options = read(paths, selection)
            ds.exact(options, ('path',))
            binary = recorded(options['path'])
        else:
            relative = Path(pinned['path'])
            ds.need(not relative.anchor and '..' not in relative.parts, 'SCAN_TOOL_UNAVAILABLE')
            binary = paths.install / '.source-scan-tools' / relative
        paths.check_path(binary)
        return dict(pinned, path=str(binary))

    def choose_git(self, paths, candidate):
        from .project_instance import read, recorded
        from .project_source_scan import scan_storage
        from .project_source_scan_process import verified_tool

        self.require_active()
        path = recorded(candidate)
        ds.need(path.name.lower() == 'git.exe' and path.parent.name.lower() == 'bin'
                and path.parent.parent.name.lower() == 'mingw64', 'SCAN_TOOL_UNAVAILABLE')
        paths.check_path(path)
        lock, _ = scan_storage(paths)
        pinned = read(paths, lock)['tools']['git']
        verified_tool(dict(pinned, path=str(path)))
        folder = paths.root / 'source-scan'
        self.directory(paths, folder)
        target = folder / 'git.json'
        with paths.guard(), locked(folder / 'git.lock'):
            raw = safe_path(target).read_bytes() if target.exists() else None
            publish(target, {'path': str(path)}, raw, lambda value: recorded(value['path']), self.require_active)
        return dict(ok=True, version=pinned['version'])
