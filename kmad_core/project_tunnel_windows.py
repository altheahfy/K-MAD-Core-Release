"""Windows primitives for the native-owned Tunnel. No public command API."""
import ctypes
from ctypes import wintypes as w
import hashlib
import json
import os
from pathlib import Path
import subprocess

from . import draft_store as ds


def kernel():
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    for name in ('CloseHandle', 'TerminateProcess', 'ResumeThread'):
        getattr(k, name).argtypes = [w.HANDLE] + ([w.UINT] if name == 'TerminateProcess' else [])
    k.ResumeThread.restype = w.DWORD
    return k


def private_directory(path):
    """Protected inheritable DACL: current OS user and SYSTEM only."""
    path = Path(path); ds.safe_root(path.parent)
    path.mkdir(exist_ok=True); ds.safe_root(path)
    k = kernel(); a = ctypes.WinDLL('advapi32', use_last_error=True)
    k.GetCurrentProcess.restype = w.HANDLE
    a.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    a.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    a.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.LPWSTR)]
    a.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    a.SetFileSecurityW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.c_void_p]
    k.LocalFree.argtypes = [ctypes.c_void_p]
    token = w.HANDLE(); sid_text = w.LPWSTR(); descriptor = ctypes.c_void_p()
    ds.need(a.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(token)), 'TUNNEL_STORAGE_FAILED')
    try:
        n = w.DWORD(); a.GetTokenInformation(token, 1, None, 0, ctypes.byref(n))
        buf = ctypes.create_string_buffer(n.value)
        ds.need(a.GetTokenInformation(token, 1, buf, n, ctypes.byref(n)), 'TUNNEL_STORAGE_FAILED')
        sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
        ds.need(a.ConvertSidToStringSidW(sid, ctypes.byref(sid_text)), 'TUNNEL_STORAGE_FAILED')
        sddl = 'D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;'+sid_text.value+')'
        ds.need(a.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None), 'TUNNEL_STORAGE_FAILED')
        ds.need(a.SetFileSecurityW(str(path), 0x80000004, descriptor), 'TUNNEL_STORAGE_FAILED')
    finally:
        if descriptor: k.LocalFree(descriptor)
        if sid_text: k.LocalFree(sid_text)
        k.CloseHandle(token)


class Lease:
    """Existence lock; non-inheritable handle, no thread ownership/release."""
    def __init__(self, identity):
        self.k = kernel()
        self.k.CreateMutexW.argtypes = [ctypes.c_void_p, w.BOOL, w.LPCWSTR]
        self.k.CreateMutexW.restype = w.HANDLE
        self.handle = self.k.CreateMutexW(None, False, 'Local\\KmadTunnel-'+hashlib.sha256(identity.encode()).hexdigest())
        duplicate = ctypes.get_last_error() == 183
        if not self.handle or duplicate:
            self.close(); raise ds.DraftError('TUNNEL_CONFLICT')

    def close(self):
        if self.handle: self.k.CloseHandle(self.handle); self.handle = None


def external_tunnels(tunnel_id):
    """Read-only scan; return IDs only, never command lines (may contain keys).

    Uninspectable clients fail closed. Profile/env-based clients cannot safely
    be attributed, so they require the Operator to resolve the ambiguity.
    This cannot exclude clients on another PC, or a manual launch after scan.
    """
    script = r"""$ErrorActionPreference='Stop';
$rows=@(Get-CimInstance Win32_Process -Filter "Name = 'tunnel-client.exe'" | ForEach-Object {
  $c=$_.CommandLine; $id=$null;
  if($c -match '(?:^|\s)--control-plane\.tunnel-id(?:=|\s+)"?(tunnel_[A-Za-z0-9_-]+)"?(?=\s|$)'){$id=$Matches[1]};
  [pscustomobject]@{pid=[int]$_.ProcessId;tunnelId=$id}
}); ConvertTo-Json -Compress -InputObject $rows"""
    exe = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    try:
        r = subprocess.run([str(exe), '-NoProfile', '-NonInteractive', '-Command', script],
                           capture_output=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
        ds.need(r.returncode == 0 and len(r.stdout) <= 65536, 'TUNNEL_CONFLICT_UNKNOWN')
        rows = json.loads(r.stdout.decode('utf-8-sig'))
        ds.need(type(rows) is list, 'TUNNEL_CONFLICT_UNKNOWN')
        ds.need(all(type(x) is dict and type(x.get('pid')) is int for x in rows), 'TUNNEL_CONFLICT_UNKNOWN')
        ds.need(all(x.get('tunnelId') for x in rows), 'TUNNEL_CONFLICT_UNKNOWN')
        return [x['pid'] for x in rows if x['tunnelId'] == tunnel_id]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise ds.DraftError('TUNNEL_CONFLICT_UNKNOWN') from None


class _Basic(ctypes.Structure):
    _fields_ = [('processTime', ctypes.c_int64), ('jobTime', ctypes.c_int64), ('flags', w.DWORD),
                ('minWS', ctypes.c_size_t), ('maxWS', ctypes.c_size_t), ('activeLimit', w.DWORD),
                ('affinity', ctypes.c_size_t), ('priority', w.DWORD), ('scheduling', w.DWORD)]


class _Limits(ctypes.Structure):
    _fields_ = [('basic', _Basic), ('io', ctypes.c_uint64 * 6), ('processMemory', ctypes.c_size_t),
                ('jobMemory', ctypes.c_size_t), ('peakProcess', ctypes.c_size_t), ('peakJob', ctypes.c_size_t)]


class _Accounting(ctypes.Structure):
    _fields_ = [('times', ctypes.c_int64 * 4), ('faults', w.DWORD), ('total', w.DWORD),
                ('active', w.DWORD), ('terminated', w.DWORD)]


class JobProcess:
    def __init__(self, argv, env, cwd):
        import _winapi
        import msvcrt
        self.k = kernel(); self.job = self.process = self.output = None
        self.k.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        self.k.CreateJobObjectW.restype = w.HANDLE
        self.k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        self.k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        self.k.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
        self.k.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
        self.k.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
        self.job = self.k.CreateJobObjectW(None, None)
        thread = None; rd = wr = null = None
        try:
            ds.need(self.job, 'TUNNEL_JOB_FAILED')
            limits = _Limits(); limits.basic.flags = 0x2000  # KILL_ON_JOB_CLOSE; no breakaway.
            ds.need(self.k.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)), 'TUNNEL_JOB_FAILED')
            rd, wr = os.pipe(); null = open(os.devnull, 'rb')
            output = msvcrt.get_osfhandle(wr); stdin = msvcrt.get_osfhandle(null.fileno())
            os.set_handle_inheritable(output, True); os.set_handle_inheritable(stdin, True)
            si = subprocess.STARTUPINFO()
            si.dwFlags = subprocess.STARTF_USESTDHANDLES
            si.hStdInput = stdin; si.hStdOutput = si.hStdError = output
            si.lpAttributeList = {'handle_list': [stdin, output]}
            # Unlike Popen, CreateProcess returns the primary thread handle.
            self.process, thread, self.pid, _ = _winapi.CreateProcess(str(argv[0]), subprocess.list2cmdline(argv),
                None, None, True, subprocess.CREATE_NO_WINDOW | 4, env, str(cwd), si)
            ds.need(self.k.AssignProcessToJobObject(self.job, self.process), 'TUNNEL_JOB_FAILED')
            from .project_session import process_start
            self.start_time = process_start(self.pid)
            ds.need(self.k.ResumeThread(thread) != 0xffffffff, 'TUNNEL_JOB_FAILED')
            self.output = os.fdopen(rd, 'rb'); rd = None
        except BaseException:
            if self.process: self.k.TerminateProcess(self.process, 1)
            self.close(); raise
        finally:
            if thread: _winapi.CloseHandle(thread)
            if wr is not None: os.close(wr)
            if rd is not None: os.close(rd)
            if null: null.close()

    def poll(self):
        code = w.DWORD()
        ds.need(self.process and self.k.GetExitCodeProcess(self.process, ctypes.byref(code)), 'TUNNEL_PROCESS_UNKNOWN')
        return None if code.value == 259 else code.value

    def active(self):
        if not self.job: return 0
        info = _Accounting()
        ds.need(self.k.QueryInformationJobObject(self.job, 1, ctypes.byref(info), ctypes.sizeof(info), None), 'TUNNEL_PROCESS_UNKNOWN')
        return info.active

    def terminate_root(self):
        if self.process and self.poll() is None: self.k.TerminateProcess(self.process, 1)

    def close(self):
        if self.job: self.k.CloseHandle(self.job); self.job = None
        if self.process: self.k.CloseHandle(self.process); self.process = None
        # Reader thread owns output until EOF; Job closure releases child writers.

    def terminate_tree(self):
        if self.job: ds.need(self.k.TerminateJobObject(self.job, 1), 'TUNNEL_STOP_FAILED')
