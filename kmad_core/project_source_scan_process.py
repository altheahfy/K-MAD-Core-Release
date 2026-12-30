"""One bounded, hidden Windows Job per read-only OSS invocation."""
import ctypes
from ctypes import wintypes as w
import hashlib
import os
from pathlib import Path
import subprocess
import time
from . import draft_store as ds

OUTPUT_LIMIT = 2 * 1024 * 1024


class IO(ctypes.Structure):
    _fields_ = [(k, ctypes.c_ulonglong) for k in ('readOps','writeOps','otherOps','readBytes','writeBytes','otherBytes')]


class Basic(ctypes.Structure):
    _fields_ = [('processTime',ctypes.c_longlong),('jobTime',ctypes.c_longlong),
                ('flags',w.DWORD),('minWorking',ctypes.c_size_t),('maxWorking',ctypes.c_size_t),
                ('processLimit',w.DWORD),('affinity',ctypes.c_size_t),('priority',w.DWORD),('scheduling',w.DWORD)]


class Extended(ctypes.Structure):
    _fields_ = [('basic',Basic),('io',IO),('processMemory',ctypes.c_size_t),
                ('jobMemory',ctypes.c_size_t),('peakProcess',ctypes.c_size_t),('peakJob',ctypes.c_size_t)]


def run(executable, argv, cwd, deadline, cancelled=None, env=None, input_bytes=b'', output_limit=OUTPUT_LIMIT):
    ds.need(os.name == 'nt', 'SCAN_PLATFORM_UNSUPPORTED')
    ds.need(cancelled is None or not cancelled.is_set(), 'CANCELLED')
    ds.need(time.monotonic() < deadline, 'SCAN_LIMIT')
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR];k.CreateJobObjectW.restype=w.HANDLE
    k.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD]
    k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE]
    k.TerminateJobObject.argtypes=[w.HANDLE,w.UINT];k.CloseHandle.argtypes=[w.HANDLE]
    job=k.CreateJobObjectW(None,None)
    ds.need(bool(job),'SCAN_UNAVAILABLE')
    proc=None
    try:
        limits=Extended();limits.basic.flags=0x2000  # KILL_ON_JOB_CLOSE
        ds.need(bool(k.SetInformationJobObject(job,9,ctypes.byref(limits),ctypes.sizeof(limits))), 'SCAN_UNAVAILABLE')
        clean={key:value for key,value in os.environ.items() if key.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP')}
        if env:clean.update(env)
        # Suspend BEFORE assigning the Job: no child can escape an assignment race.
        proc=subprocess.Popen([str(executable),*argv],cwd=cwd,env=clean,shell=False,
             stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
             creationflags=subprocess.CREATE_NO_WINDOW | 0x4)
        ds.need(bool(k.AssignProcessToJobObject(job,int(proc._handle))), 'SCAN_UNAVAILABLE')
        resume=ctypes.WinDLL('ntdll').NtResumeProcess;resume.argtypes=[w.HANDLE];resume.restype=ctypes.c_long
        ds.need(resume(int(proc._handle)) == 0,'SCAN_UNAVAILABLE')
        pending=input_bytes
        while True:
            ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
            ds.need(time.monotonic()<deadline,'SCAN_LIMIT')
            try:
                out,err=proc.communicate(pending,timeout=min(.05,max(.001,deadline-time.monotonic())))
                ds.need(len(out)+len(err)<=output_limit,'SCAN_LIMIT')
                return proc.returncode,out,err
            except subprocess.TimeoutExpired as exc:
                pending=None
                ds.need(len(exc.output or b'')+len(exc.stderr or b'')<=output_limit,'SCAN_LIMIT')
    finally:
        # Kill grandchildren too, including those retaining redirected pipes.
        k.TerminateJobObject(job,1)
        if proc:
            if proc.poll() is None:proc.kill()
            proc.communicate(timeout=2)
        k.CloseHandle(job)


def verified_tool(entry):
    p=Path(entry['path'])
    ds.need(p.is_absolute() and p.is_file(),'SCAN_TOOL_UNAVAILABLE')
    from .project_source_scan import checked
    checked(p,p.parent)
    ds.need(hashlib.sha256(p.read_bytes()).hexdigest()==entry['sha256'],'SCAN_TOOL_UNAVAILABLE')
    return p
