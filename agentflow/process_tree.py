"""A program and everything it starts, killed together, even after the program itself has exited."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from contextlib import suppress
from typing import Any

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    CREATE_SUSPENDED = 0x4
    KILL_ON_JOB_CLOSE = 0x2000
    EXTENDED_LIMITS = 9  # JobObjectExtendedLimitInformation
    ACCESS = 0x0001 | 0x0100 | 0x0800  # terminate, set quota, suspend and resume

    class Limits(ctypes.Structure):
        """JOBOBJECT_EXTENDED_LIMIT_INFORMATION, with the parts we do not set left as padding."""
        _fields_ = [
            ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
            ("min_working_set", ctypes.c_size_t), ("max_working_set", ctypes.c_size_t),
            ("active_processes", wintypes.DWORD), ("affinity", ctypes.c_size_t),
            ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD),
            ("io_counters", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]

    def need(result: Any) -> Any:
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())
        return result

    def new_job() -> Any:
        """Windows kills everything in the job when we close it, or when we die ourselves."""
        job = need(kernel32.CreateJobObjectW(None, None))
        limits = Limits(flags=KILL_ON_JOB_CLOSE)
        need(kernel32.SetInformationJobObject(job, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)))
        return job

    def put_in_job(job: Any, pid: int) -> None:
        """The program starts suspended, so it cannot start anything before it is in the job."""
        handle = need(kernel32.OpenProcess(ACCESS, False, pid))
        try:
            need(kernel32.AssignProcessToJobObject(job, handle))
            if ntdll.NtResumeProcess(handle):
                raise OSError(f"cannot resume process {pid}")
        finally:
            kernel32.CloseHandle(handle)


class ProcessTree:
    def __init__(self, cmd: list[str], **options: Any) -> None:
        self.proc: subprocess.Popen[str]
        if sys.platform == "win32":
            self.job = new_job()
            self.proc = subprocess.Popen(cmd, creationflags=CREATE_SUSPENDED, **options)
            try:
                put_in_job(self.job, self.proc.pid)
            except BaseException:
                self.proc.kill()
                raise
        else:
            self.proc = subprocess.Popen(cmd, start_new_session=True, **options)

    def kill(self) -> None:
        """Safe to call when the program has exited: what it left running is killed all the same."""
        if sys.platform == "win32":
            job, self.job = self.job, None
            if job:
                kernel32.TerminateJobObject(job, 1)
                kernel32.CloseHandle(job)
        else:
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(self.proc.pid, signal.SIGKILL)
        self.proc.wait()
