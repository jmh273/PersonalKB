"""測試用:依 PID 判斷行程還在不在。

🔴 Windows 上 MUST NOT 用 `os.kill(pid, 0)`:那會直接結束該行程。
"""

import os
import sys
import time


def pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def wait_gone(pids: list[int], timeout: float = 5.0) -> list[int]:
    """等這些 PID 消失;回傳時限到了還活著的。"""
    deadline = time.monotonic() + timeout
    remaining = [pid for pid in pids if pid_alive(pid)]
    while remaining and time.monotonic() < deadline:
        time.sleep(0.05)
        remaining = [pid for pid in remaining if pid_alive(pid)]
    return remaining


def logged_pids(log: str) -> list[int]:
    try:
        with open(log) as handle:
            return [int(line) for line in handle.read().split()]
    except FileNotFoundError:
        return []
