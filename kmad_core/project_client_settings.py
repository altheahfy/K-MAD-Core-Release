"""Private native Claude local-Code user-scope adapter. Never an MCP writer.

Tests inject a fixture home and process probe. Production resolves only home;
no renderer-supplied path, executable, or settings bytes are accepted.
"""
import contextlib
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
from . import draft_store as ds
from .project_document import safe_path, locked
from .project_participants import _crypt


def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest() if raw is not None else None


def preserve_dacl(source,target):
    """Copy the existing access boundary before writing any settings bytes."""
    api=ctypes.WinDLL('advapi32',use_last_error=True)
    api.GetFileSecurityW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(wintypes.DWORD)]
    api.SetFileSecurityW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,ctypes.c_void_p]
    size=wintypes.DWORD();api.GetFileSecurityW(str(source),4,None,0,ctypes.byref(size))
    ds.need(size.value>0,'SETTINGS_SECURITY_UNAVAILABLE');buffer=ctypes.create_string_buffer(size.value)
    ds.need(bool(api.GetFileSecurityW(str(source),4,buffer,size,ctypes.byref(size))),'SETTINGS_SECURITY_UNAVAILABLE')
    ds.need(bool(api.SetFileSecurityW(str(target),4|0x80000000,buffer)),'SETTINGS_SECURITY_UNAVAILABLE')


def replace_open_file(source,target):
    """Win10+ atomic rename while the prior file is held against writers.

    FILE_RENAME_INFO / FileRenameInfoEx: Microsoft Learn winbase reference.
    No fallback that drops the exclusion handle on an unsupported filesystem.
    """
    class Rename(ctypes.Structure):
        _fields_=[('flags',wintypes.DWORD),('root',wintypes.HANDLE),
                  ('length',wintypes.DWORD),('name',wintypes.WCHAR*1)]
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateFileW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    k.CreateFileW.restype=wintypes.HANDLE;k.CloseHandle.argtypes=[wintypes.HANDLE]
    k.SetFileInformationByHandle.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
    h=k.CreateFileW(str(source),0x10000,1|2|4,None,3,0x80,None)
    ds.need(h!=ctypes.c_void_p(-1).value,'SETTINGS_BUSY')
    try:
        name=str(target).encode('utf-16-le');size=Rename.name.offset+len(name)
        buffer=ctypes.create_string_buffer(size);info=ctypes.cast(buffer,ctypes.POINTER(Rename)).contents
        info.flags=3;info.root=None;info.length=len(name)
        ctypes.memmove(ctypes.addressof(buffer)+Rename.name.offset,name,len(name))
        ds.need(bool(k.SetFileInformationByHandle(h,22,buffer,size)),'SETTINGS_BUSY')
    finally:k.CloseHandle(h)


def writers():
    # Fixed OS program/script, never repository code, shell interpolation or profile.
    ps=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    script='[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new(); Get-CimInstance Win32_Process | Select-Object ProcessId,Name,CommandLine | ConvertTo-Json -Compress'
    try:
        r=subprocess.run([str(ps),'-NoProfile','-NonInteractive','-Command',script],capture_output=True,
                         timeout=8,creationflags=0x08000000,check=True)
        rows=json.loads(r.stdout.decode('utf-8-sig'));rows=rows if isinstance(rows,list) else [rows]
    except (OSError,ValueError,subprocess.SubprocessError):
        raise ds.DraftError('SETTINGS_BUSY','Cannot inspect settings writers. Save/close Claude App and CLI, then retry.') from None
    blocked=[]
    for row in rows:
        name=str(row.get('Name','')).lower();cmd=row.get('CommandLine')
        if 'claude' in name or (name in ('node.exe','bun.exe') and (not cmd or 'claude' in cmd.lower())):
            blocked.append(dict(pid=row['ProcessId'],name=name))
    return blocked


@contextlib.contextmanager
def protect_existing(path):
    """Deny opens for writing while permitting our atomic name exchange.

The native close/writer probe is also required: a Core lock is not an
exclusion mechanism for a client's independent atomic replacement writer.
"""
    if not path.exists():yield;return
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateFileW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    k.CreateFileW.restype=wintypes.HANDLE;k.CloseHandle.argtypes=[wintypes.HANDLE]
    h=k.CreateFileW(str(path),0x80000000,1|4,None,3,0x80,None)
    ds.need(h!=ctypes.c_void_p(-1).value,'SETTINGS_BUSY')
    try:yield
    finally:k.CloseHandle(h)


class ClientSettings:
    def __init__(self, session_path, installation, *, home=None, probe=None):
        self.session=Path(session_path);self.home=Path.home() if home is None else Path(home)
        self.path=self.home/'.claude.json';self.probe=probe or writers
        self.key='kmad-common-'+installation[:8]
        self.pending=None
        self.stage='idle'
        self.status='設定保存未確認'
        self.state=safe_path(self.session.parent/'client-settings-recovery.json')

    def inspect_existing(self):
        """Read only known K-MAD metadata. Never run commands or infer effective scope."""
        self.scope()
        raw = safe_path(self.path).read_bytes() if self.path.exists() else None
        value = ds.decode(raw, 8*1024*1024) if raw is not None else {}
        ds.need(type(value) is dict, 'CONFIG_INVALID')
        entries = []
        def inspect(mapping, scope, workspace=None):
            ds.need(type(mapping) is dict, 'CONFIG_INVALID')
            for name, entry in mapping.items():
                if name != 'kmad-project' and not name.startswith('kmad-common-'):
                    continue
                match = False
                if type(entry) is dict:
                    args = entry.get('args')
                    if type(args) is list and all(type(x) is str for x in args):
                        expected = ['-I', str(Path(__file__).parent/'project_bridge.py'),
                                    '--project-session', str(self.session)]
                        allowed = ([], ['--allow-draft-writes'], ['--common-roles'],
                                   ['--allow-draft-writes','--common-roles'])
                        match = (entry.get('type','stdio') == 'stdio' and
                                 entry.get('command') == sys.executable and
                                 args[:4] == expected and args[4:] in allowed and
                                 not entry.get('env'))
                entries.append(dict(serverName=name, scope=scope, workspace=workspace,
                                    targetMatches=match, effective='UNVERIFIED'))
        inspect(value.get('mcpServers',{}), 'user')
        projects = value.get('projects',{})
        ds.need(type(projects) is dict, 'CONFIG_INVALID')
        for workspace, project in projects.items():
            ds.need(type(project) is dict, 'CONFIG_INVALID')
            inspect(project.get('mcpServers',{}), 'local', workspace)
        return dict(ok=True, entries=entries, unchanged=True,
                    configuration='設定内候補・実効接続未確認' if entries else '既存登録未検出',
                    migrationAvailable=False,
                    notice='Claude Code local scope can cover all worktrees of the same git common root; it does not cover unrelated repositories. CLI printed cwd is not proof of the stored scope key. Other project/managed settings may override it. Verify effective scope from an unrelated repository or nonrepo folder. Core settings writer remains held; use the bundled official-client guide.')

    def classify_recovery(self):
        """Classify without decrypting a backup; preview binds exact metadata and hash."""
        try:
            r = self.recovery()
            if not r['available']:
                return dict(ok=True, available=False, classification='none')
            raw = safe_path(self.path).read_bytes() if self.path.exists() else None
            current = fingerprint(raw)
            known = (r['beforeHash'] != r['appliedHash'] and
                     safe_path(r['backup']).is_file())
            state = ('before' if current == r['beforeHash'] else
                     'applied' if current == r['appliedHash'] else 'third') if known else 'unknown'
            metadata = self.state.read_bytes()
            preview = str(uuid.uuid4())
            self.recovery_pending = dict(id=preview, metadata=metadata, current=current)
            return dict(r, classification=state, currentHash=current, previewId=preview,
                        restoreAvailable=False, backupRetained=True)
        except (ds.DraftError, OSError, ValueError, TypeError):
            self.recovery_pending = None
            return dict(ok=True, available=True, classification='unknown',
                        restoreAvailable=False, backupRetained=True)

    def abandon_retaining_evidence(self, preview_id):
        p = getattr(self, 'recovery_pending', None)
        ds.need(p is not None and p['id'] == preview_id, 'PREVIEW_STALE')
        with locked(self.session.parent/'client-settings-recovery.lock'):
            ds.need(self.state.exists() and self.state.read_bytes() == p['metadata'], 'PREVIEW_STALE')
            r = self.recovery()
            current = fingerprint(safe_path(self.path).read_bytes() if self.path.exists() else None)
            ds.need(current == p['current'] == r['beforeHash'] and
                    r['beforeHash'] != r['appliedHash'] and safe_path(r['backup']).is_file(),
                    'CONFIG_CONFLICT')
            retained = safe_path(self.state.with_name('client-settings-recovery.retained-'+preview_id+'.json'))
            ds.need(not retained.exists(), 'PREVIEW_STALE')
            os.rename(self.state, retained)
            ds.need(not self.state.exists() and retained.read_bytes() == p['metadata'], 'COMMIT_UNKNOWN')
            self.recovery_pending = None
            return dict(ok=True, abandoned=True, settingsUnchanged=True, backupRetained=True)

    def quiet(self):
        active=self.probe()
        ds.need(not active,'SETTINGS_BUSY','Save/close Claude App (including tray) and CLI, then retry. Writers: '+
                ', '.join(str(p['pid'])+' '+p['name'] for p in active))

    def scope(self):
        ds.need(os.name=='nt' and not any(os.environ.get(k) for k in ('CLAUDE_CONFIG_DIR','WSL_DISTRO_NAME','SSH_CONNECTION')),
                'CONFIG_SCOPE_UNSUPPORTED')
        managed=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'ClaudeCode/managed-mcp.json'
        ds.need(not managed.exists() and not managed.with_name('managed-settings.json').exists(),'CONFIG_SCOPE_UNSUPPORTED')
        # Known Desktop override has priority. Read only to detect our key;
        # never expose unrelated values, account data or credentials.
        desktop=self.home/'AppData/Roaming/Claude/claude_desktop_config.json'
        if desktop.exists():
            value=ds.decode(safe_path(desktop).read_bytes(),8*1024*1024)
            ds.need(type(value) is dict and type(value.get('mcpServers',{})) is dict,'CONFIG_SCOPE_UNSUPPORTED')
            ds.need(self.key not in value.get('mcpServers',{}),'CONFIG_SCOPE_CONFLICT')

    def read(self):
        p=safe_path(self.path)
        raw=p.read_bytes() if p.exists() else None
        value=ds.decode(raw,8*1024*1024) if raw is not None else {}
        ds.need(type(value) is dict,'CONFIG_INVALID')
        ds.need(type(value.get('mcpServers',{})) is dict,'CONFIG_INVALID')
        # Local scopes in the user settings can override this same name.
        projects=value.get('projects',{})
        ds.need(type(projects) is dict,'CONFIG_INVALID')
        for project in projects.values():
            ds.need(type(project) is dict,'CONFIG_INVALID')
            ds.need(self.key not in project.get('mcpServers',{}),'CONFIG_SCOPE_CONFLICT')
        return raw,value

    def preview(self):
        self.scope()
        raw,value=self.read()
        python=safe_path(sys.executable);bridge=safe_path(Path(__file__).parent/'project_bridge.py')
        ds.need(python.is_file() and bridge.is_file() and self.session.is_file(),'CONFIG_RUNTIME_MISSING')
        entry=dict(type='stdio',command=str(python),args=['-I',str(bridge),'--project-session',str(self.session),'--common-roles'])
        current=value.get('mcpServers',{}).get(self.key)
        ds.need(current is None or current==entry,'CONFIG_NAME_CONFLICT')
        self.pending=dict(id=str(uuid.uuid4()),before=raw,entry=entry,unchanged=current==entry)
        return dict(ok=True,previewId=self.pending['id'],target=str(self.path),scope='user',serverName=self.key,
                    beforeHash=fingerprint(raw),unchanged=current==entry,
                    notice='All local Code working folders. One entry only; JSON formatting may change. Save/close App, tray and CLI before applying. Scope overrides are not supported; actual connection remains unverified.')

    def apply(self, preview_id):
        p=self.pending;ds.need(p is not None and p['id']==preview_id,'PREVIEW_STALE')
        self.stage='quiet';self.scope();self.quiet()
        with locked(self.home/'.kmad-client-settings.lock'),protect_existing(self.path):
            raw,value=self.read();ds.need(raw==p['before'],'CONFIG_CONFLICT')
            if p['unchanged']:self.pending=None;self.status='設定保存・応答未確認';return dict(ok=True,saved=True,unchanged=True)
            # Preserve every unrelated JSON value. Full original bytes are DPAPI
            # protected in a same-directory backup, retained until native deletion.
            value.setdefault('mcpServers',{})[self.key]=p['entry'];after=ds.encode(value)
            self.stage='recovery-check'
            ds.need(not self.state.exists(),'BACKUP_RETAINED','A previous settings attempt is retained; inspect its state first.')
            self.stage='backup'
            backup=safe_path(self.home/('.kmad-claude-'+p['id']+'.backup.dpapi'))
            protected=_crypt(ds.encode(dict(existed=raw is not None,bytes=(raw or b'').hex())))
            with backup.open('xb') as f:f.write(protected);f.flush();os.fsync(f.fileno())
            recovery=dict(backup=str(backup),beforeHash=fingerprint(raw),appliedHash=fingerprint(after),target=str(self.path))
            self.stage='recovery'
            self._save_recovery(recovery)
            self._exchange(raw,after)
            self.pending=None;self.status='設定保存・応答未確認'
            return dict(ok=True,saved=True,unchanged=False,appliedHash=fingerprint(after),backup=str(backup),status='設定保存・応答未確認')

    def _save_recovery(self,value):
        # Refuse a second overwrite while an earlier recovery is retained.
        ds.need(not self.state.exists(),'BACKUP_RETAINED','Restore or explicitly delete the retained backup before another settings change.')
        with self.state.open('xb') as f:f.write(ds.encode(value));f.flush();os.fsync(f.fileno())

    def _exchange(self,before,after):
        self.stage='temp'
        temp=safe_path(self.home/('.kmad-settings-'+str(uuid.uuid4())+'.tmp'))
        with temp.open('xb') as f:
            if before is not None:
                self.stage='dacl';preserve_dacl(self.path,temp)
            f.write(after);f.flush();os.fsync(f.fileno())
        self.stage='quiet-recheck';self.quiet()
        self.stage='before-cas'
        ds.need((safe_path(self.path).read_bytes() if self.path.exists() else None)==before,'CONFIG_CONFLICT')
        self.stage='exchange'
        if before is None:os.rename(temp,self.path)
        else:replace_open_file(temp,self.path)
        self.stage='readback'
        ds.need(safe_path(self.path).read_bytes()==after,'COMMIT_UNKNOWN')

    def recovery(self):
        if not self.state.exists():return dict(ok=True,available=False)
        r=ds.decode(safe_path(self.state).read_bytes())
        ds.exact(r,('backup','beforeHash','appliedHash','target'))
        ds.need(r['target']==str(self.path),'CONFIG_SCOPE_UNSUPPORTED')
        def valid_hash(value):
            return type(value) is str and len(value)==64 and all(c in '0123456789abcdef' for c in value)
        ds.need((r['beforeHash'] is None or valid_hash(r['beforeHash'])) and valid_hash(r['appliedHash']),'CONFIG_INVALID')
        b=safe_path(r['backup']);ds.need(b.parent==self.home and b.name.startswith('.kmad-claude-') and b.suffix=='.dpapi','CONFIG_INVALID')
        return dict(ok=True,available=True,**r)

    def restore(self, expected_hash):
        r=self.recovery();ds.need(r['available'] and r['appliedHash']==expected_hash,'PREVIEW_STALE')
        self.scope();self.quiet()
        with locked(self.home/'.kmad-client-settings.lock'),protect_existing(self.path):
            current,_=self.read();ds.need(fingerprint(current)==expected_hash,'CONFIG_CONFLICT')
            original=ds.decode(_crypt(safe_path(r['backup']).read_bytes(),True))
            raw=bytes.fromhex(original['bytes']);ds.need(fingerprint(raw if original['existed'] else None)==r['beforeHash'],'BACKUP_INVALID')
            if original['existed']:self._exchange(current,raw)
            else:
                self.quiet();ds.need(self.path.read_bytes()==current,'CONFIG_CONFLICT');self.path.unlink()
            self.status='元設定へ復元済み・接続再確認必要'
            return dict(ok=True,restored=True,backupRetained=True)

    def delete_backup(self, expected_hash):
        r=self.recovery();ds.need(r['available'] and r['appliedHash']==expected_hash,'PREVIEW_STALE')
        safe_path(r['backup']).unlink();safe_path(self.state).unlink()
        return dict(ok=True,deleted=True)
