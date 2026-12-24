"""在不顯示的桌面上,用真的選擇視窗驗整個主程式(import-source-picker D8)。

用法(在 backend/):
    uv run python tools/check_source_picker.py                # 原始碼模式
    uv run python tools/check_source_picker.py --exe <路徑>   # 建好的執行檔

🔴 使用者的桌面 MUST NOT 跳出視窗:整個主程式以 `CreateProcessW` 的 `lpDesktop` 啟動在另建的桌面上
(`subprocess.STARTUPINFO` 沒有 `lpDesktop`,會被默默忽略,不能用)。啟動主程式前先以一個小行程證明
`lpDesktop` 有生效;在那個桌面上找到對話框之前不送任何操作。建立桌面失敗就結束,不退回一般桌面。

退出碼:0 全部通過;1 有案例失敗;2 準備工作失敗(沒有啟動主程式,或主程式起不來)。
"""

import argparse
import ctypes
import http.client
import json
import msvcrt
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from ctypes import wintypes
from pathlib import Path
from typing import IO, Any

BACKEND = Path(__file__).resolve().parents[1]
DESKTOP_NAME = f"pkb-picker-check-{os.getpid()}"
PICKER = "/api/v1/source-picker/"

_GENERIC_ALL = 0x10000000
_UOI_NAME = 2
_CREATE_SUSPENDED = 0x4
_CREATE_NEW_PROCESS_GROUP = 0x200
_CREATE_UNICODE_ENVIRONMENT = 0x400
_CREATE_NO_WINDOW = 0x08000000
_STARTF_USESTDHANDLES = 0x100
_JOB_KILL_ON_CLOSE = 0x2000
_JOB_EXTENDED_LIMIT_INFORMATION = 9
_WM_SETTEXT = 0x000C
_WM_GETTEXT = 0x000D
_WM_COMMAND = 0x0111
_IDOK = 1
_IDCANCEL = 2
_GWL_EXSTYLE = -20
_WS_EX_TOPMOST = 0x8
_SMTO_ABORTIFHUNG = 0x2


class _StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimits),
        ("IoInfo", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _declare(function: Any, restype: Any, *argtypes: Any) -> None:
    function.restype = restype
    function.argtypes = list(argtypes)


_declare(_user32.CreateDesktopW, wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p,
         wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p)
_declare(_user32.CloseDesktop, wintypes.BOOL, wintypes.HANDLE)
_declare(_user32.SetThreadDesktop, wintypes.BOOL, wintypes.HANDLE)
_declare(_user32.GetProcessWindowStation, wintypes.HANDLE)
_declare(_user32.GetUserObjectInformationW, wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
         wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
_declare(_user32.EnumDesktopWindows, wintypes.BOOL, wintypes.HANDLE, _EnumProc, wintypes.LPARAM)
_declare(_user32.EnumChildWindows, wintypes.BOOL, wintypes.HWND, _EnumProc, wintypes.LPARAM)
_declare(_user32.GetClassNameW, ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
_declare(_user32.IsWindowVisible, wintypes.BOOL, wintypes.HWND)
_declare(_user32.GetParent, wintypes.HWND, wintypes.HWND)
_declare(_user32.GetDlgCtrlID, ctypes.c_int, wintypes.HWND)
_declare(_user32.GetWindowLongW, ctypes.c_long, wintypes.HWND, ctypes.c_int)
_declare(_user32.SendMessageTimeoutW, ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
         ctypes.c_void_p, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t))
_declare(_user32.PostMessageW, wintypes.BOOL, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_declare(_kernel32.CreateProcessW, wintypes.BOOL, wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p,
         ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
         ctypes.POINTER(_StartupInfo), ctypes.POINTER(_ProcessInformation))
_declare(_kernel32.CreateJobObjectW, wintypes.HANDLE, ctypes.c_void_p, wintypes.LPCWSTR)
_declare(_kernel32.SetInformationJobObject, wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
         wintypes.DWORD)
_declare(_kernel32.AssignProcessToJobObject, wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE)
_declare(_kernel32.ResumeThread, wintypes.DWORD, wintypes.HANDLE)
_declare(_kernel32.WaitForSingleObject, wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
_declare(_kernel32.TerminateProcess, wintypes.BOOL, wintypes.HANDLE, wintypes.UINT)
_declare(_kernel32.CloseHandle, wintypes.BOOL, wintypes.HANDLE)


class SetupError(Exception):
    """準備工作失敗。"""


def _win_error(step: str) -> SetupError:
    return SetupError(f"{step} 失敗(Win32 錯誤 {ctypes.get_last_error()})")


def _object_name(handle: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    needed = wintypes.DWORD()
    if not _user32.GetUserObjectInformationW(handle, _UOI_NAME, buffer, ctypes.sizeof(buffer), ctypes.byref(needed)):
        raise _win_error("GetUserObjectInformationW")
    return buffer.value


class Child:
    """在指定桌面上啟動的行程;放進 job,關閉時連同它的子行程一起結束(只結束自己啟動的)。"""

    def __init__(
        self, command: list[str], cwd: Path, env: dict[str, str], desktop: str, log: IO[bytes]
    ) -> None:
        handle = msvcrt.get_osfhandle(log.fileno())
        os.set_handle_inheritable(handle, True)
        startup = _StartupInfo()
        startup.cb = ctypes.sizeof(startup)
        startup.lpDesktop = desktop
        startup.dwFlags = _STARTF_USESTDHANDLES
        startup.hStdOutput = handle
        startup.hStdError = handle
        block = "".join(f"{key}={value}\0" for key, value in sorted(env.items(), key=lambda kv: kv[0].upper()))
        environment = ctypes.create_unicode_buffer(block + "\0")
        command_line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
        info = _ProcessInformation()
        self.job = _kernel32.CreateJobObjectW(None, None)
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = _JOB_KILL_ON_CLOSE
        if not self.job or not _kernel32.SetInformationJobObject(
            self.job, _JOB_EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits)
        ):
            raise _win_error("建立 job")
        flags = _CREATE_SUSPENDED | _CREATE_NEW_PROCESS_GROUP | _CREATE_UNICODE_ENVIRONMENT | _CREATE_NO_WINDOW
        if not _kernel32.CreateProcessW(
            None, command_line, None, None, True, flags, environment, str(cwd),
            ctypes.byref(startup), ctypes.byref(info),
        ):
            raise _win_error("CreateProcessW")
        self.handle: int = info.hProcess
        self.pid: int = info.dwProcessId
        if not _kernel32.AssignProcessToJobObject(self.job, self.handle):
            _kernel32.TerminateProcess(self.handle, 1)
            raise _win_error("AssignProcessToJobObject")
        _kernel32.ResumeThread(info.hThread)
        _kernel32.CloseHandle(info.hThread)

    def wait(self, seconds: float) -> bool:
        return bool(_kernel32.WaitForSingleObject(self.handle, int(seconds * 1000)) == 0)

    def close(self) -> None:
        _kernel32.CloseHandle(self.job)  # KILL_ON_JOB_CLOSE
        _kernel32.WaitForSingleObject(self.handle, 10_000)
        _kernel32.CloseHandle(self.handle)


def _wait_for(probe: Callable[[], Any], seconds: float, what: str) -> Any:
    deadline = time.monotonic() + seconds
    while True:
        found = probe()
        if found:
            return found
        if time.monotonic() >= deadline:
            raise AssertionError(f"{seconds:g} 秒內沒有等到:{what}")
        time.sleep(0.05)


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


# --- 隱藏桌面上的視窗(呼叫端的執行緒已 SetThreadDesktop 到那個桌面) ---


def _class_of(window: int) -> str:
    name = ctypes.create_unicode_buffer(64)
    _user32.GetClassNameW(window, name, len(name))
    return name.value


def _dialogs(desktop: int) -> list[int]:
    found: list[int] = []

    def visit(window: int, _param: int) -> bool:
        if _class_of(window) == "#32770" and _user32.IsWindowVisible(window):
            found.append(window)
        return True

    _user32.EnumDesktopWindows(desktop, _EnumProc(visit), 0)
    return found


def _file_name_edit(dialog: int) -> int | None:
    """「檔案名稱」或「資料夾」的輸入框:下拉方塊裡的 Edit,或直接放在對話框上的 Edit。"""
    found: list[int] = []

    def visit(window: int, _param: int) -> bool:
        if _class_of(window) == "Edit" and _user32.IsWindowVisible(window):
            parent = _user32.GetParent(window)
            if parent == dialog or _class_of(parent) == "ComboBox":
                found.append(window)
        return True

    _user32.EnumChildWindows(dialog, _EnumProc(visit), 0)
    return found[-1] if found else None


def _send(window: int, message: int, wparam: int, lparam: Any) -> int:
    result = ctypes.c_size_t()
    if not _user32.SendMessageTimeoutW(
        window, message, wparam, lparam, _SMTO_ABORTIFHUNG, 5000, ctypes.byref(result)
    ):
        raise AssertionError(f"送訊息 {message:#x} 沒有回應(Win32 錯誤 {ctypes.get_last_error()})")
    return result.value


def _type_name(edit: int, text: str) -> None:
    buffer = ctypes.create_unicode_buffer(text)
    _send(edit, _WM_SETTEXT, 0, ctypes.cast(buffer, ctypes.c_void_p))
    back = ctypes.create_unicode_buffer(len(text) + 16)
    _send(edit, _WM_GETTEXT, len(back), ctypes.cast(back, ctypes.c_void_p))
    _expect(back.value == text, f"輸入框的內容是 {back.value!r}")


def _press(dialog: int, button: int) -> None:
    _user32.PostMessageW(dialog, _WM_COMMAND, button, 0)


# --- HTTP ---


class Request:
    """在背景送一個要求;`abort` 直接關掉連線(等同使用者關掉分頁)。"""

    def __init__(self, port: int, body: dict[str, str]) -> None:
        self.connection = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        self.status: int | None = None
        self.body: Any = None
        self.done = threading.Event()
        self.connection.request(
            "PUT", PICKER, json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        self.socket = self.connection.sock
        self.thread = threading.Thread(target=self._read, daemon=True)

    def start(self) -> "Request":
        self.thread.start()
        return self

    def _read(self) -> None:
        try:
            response = self.connection.getresponse()
            self.status = response.status
            self.body = json.loads(response.read())
        except (OSError, ValueError, http.client.HTTPException):
            pass
        finally:
            self.done.set()

    def result(self, seconds: float = 20) -> tuple[int | None, Any]:
        _expect(self.done.wait(seconds), f"{seconds:g} 秒內沒有收到回應")
        return self.status, self.body

    def abort(self) -> None:
        """不讀回應、直接斷線。`close` 單獨不夠:讀回應的執行緒還握著它,連線不會真的關。"""
        assert self.socket is not None
        self.socket.shutdown(socket.SHUT_RDWR)
        self.socket.close()


def _get(port: int, path: str, timeout: float = 5) -> tuple[int, Any]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _same_paths(actual: list[str], expected: list[Path]) -> bool:
    return sorted(os.path.normcase(os.path.realpath(p)) for p in actual) == sorted(
        os.path.normcase(os.path.realpath(p)) for p in expected
    )


class Harness:
    def __init__(self, child: Child, desktop: int, port: int, source: Path, log: Path) -> None:
        self.child, self.desktop, self.port, self.source, self.log = child, desktop, port, source, log
        self.files = [source / "講義 甲.pdf", source / "會議 紀錄 乙.docx"]
        self.opened_on_desktop = False

    def dialogs(self) -> list[int]:
        return _dialogs(self.desktop)

    def open(self, mode: str) -> tuple[Request, int]:
        """送出開窗要求,等對話框出現在隱藏桌面上。"""
        _expect(not self.dialogs(), "開窗前桌面上已經有對話框")
        request = Request(self.port, {"kind": "documents", "mode": mode, "initial": str(self.source)}).start()
        try:
            _wait_for(lambda: self.dialogs() or request.done.is_set(), 20, "隱藏桌面上的對話框")
            windows = self.dialogs()
            _expect(bool(windows), "要求已經回應,沒有開出對話框")
        except AssertionError as exc:
            raise AssertionError(f"{exc};開窗要求的回應:{request.status} {request.body}") from exc
        window = windows[0]
        self.opened_on_desktop = True
        return request, window

    def reopen(self, mode: str, seconds: float) -> tuple[Request, int, int]:
        """前一個視窗剛關掉:409 就再試,`seconds` 秒內要開得出來;回傳第三項是被拒絕的次數。"""
        deadline = time.monotonic() + seconds
        refused = 0
        while True:
            try:
                return (*self.open(mode), refused)
            except AssertionError:
                if time.monotonic() >= deadline:
                    raise
                refused += 1
                time.sleep(0.2)

    def closed(self, seconds: float = 8) -> None:
        _wait_for(lambda: not self.dialogs(), seconds, "對話框關閉")

    def cancel(self, request: Request, window: int) -> None:
        _wait_for(lambda: _file_name_edit(window), 15, "輸入框")
        _press(window, _IDCANCEL)
        status, body = request.result()
        _expect((status, body) == (200, {"paths": []}), f"取消得到 {status} {body}")
        self.closed()

    def case_multi_select(self) -> str:
        request, window = self.open("files")
        edit = _wait_for(lambda: _file_name_edit(window), 15, "檔案名稱輸入框")
        time.sleep(0.5)  # 清單是非同步載入的
        _type_name(edit, " ".join(f'"{path.name}"' for path in self.files))
        _press(window, _IDOK)
        status, body = request.result()
        _expect(status == 200 and _same_paths(body["paths"], self.files), f"得到 {status} {body}")
        self.closed()
        return f"取回 {len(body['paths'])} 個完整路徑"

    def case_folder(self) -> str:
        request, window = self.open("folder")
        _wait_for(lambda: _file_name_edit(window), 15, "資料夾輸入框")
        time.sleep(0.5)
        _press(window, _IDOK)  # 起始位置加空白輸入 = 選目前資料夾
        status, body = request.result()
        _expect(status == 200 and _same_paths(body["paths"], [self.source]), f"得到 {status} {body}")
        self.closed()
        return "取回起始資料夾"

    def case_cancel(self) -> str:
        request, window = self.open("files")
        self.cancel(request, window)
        return "取消得 200 []"

    def case_second_request(self) -> str:
        request, window = self.open("files")
        status, body = Request(self.port, {"kind": "documents", "mode": "folder", "initial": ""}).start().result(5)
        _expect(status == 409, f"第二個要求得到 {status} {body}")
        time.sleep(0.5)
        _expect(self.dialogs() == [window], f"對話框有 {len(self.dialogs())} 個")
        self.cancel(request, window)
        return "第二個要求得 409,視窗仍只有一個"

    def case_version_responds(self) -> str:
        request, window = self.open("files")
        started = time.monotonic()
        status, _body = _get(self.port, "/api/v1/version", timeout=1)
        elapsed = time.monotonic() - started
        _expect(status == 200 and elapsed < 1, f"/version 得 {status},花 {elapsed:.2f} 秒")
        self.cancel(request, window)
        return f"/version {elapsed * 1000:.0f} 毫秒"

    def case_topmost(self) -> str:
        request, window = self.open("files")
        _wait_for(
            lambda: _user32.GetWindowLongW(window, _GWL_EXSTYLE) & _WS_EX_TOPMOST, 10, "對話框有 TOPMOST"
        )
        self.cancel(request, window)
        return "對話框有 WS_EX_TOPMOST"

    def case_disconnect(self) -> str:
        request, window = self.open("files")
        _wait_for(lambda: _file_name_edit(window), 15, "輸入框")
        started = time.monotonic()
        request.abort()
        self.closed(8)
        elapsed = time.monotonic() - started
        # 視窗先消失,對話框執行緒隨後才收尾放掉忙碌旗標;在那之前的要求會得到 409
        again, window, refused = self.reopen("files", 8)
        reopened = time.monotonic() - started
        self.cancel(again, window)
        return f"中斷後 {elapsed:.2f} 秒視窗消失,{reopened:.2f} 秒時已再開出新視窗(期間被 409 拒絕 {refused} 次)"

    def case_ctrl_break(self) -> str:
        """最後一個案例:主程式會結束。"""
        request, window = self.open("files")
        _wait_for(lambda: _file_name_edit(window), 15, "輸入框")
        helper = (
            "import ctypes, sys\n"
            "k = ctypes.WinDLL('kernel32')\n"
            "k.FreeConsole()\n"
            "pid = int(sys.argv[1])\n"
            "sys.exit(0 if k.AttachConsole(pid) and k.GenerateConsoleCtrlEvent(1, pid) else 1)\n"
        )
        started = time.monotonic()
        sent = subprocess.run(
            [sys.executable, "-c", helper, str(self.child.pid)], creationflags=_CREATE_NO_WINDOW, timeout=30
        )
        _expect(sent.returncode == 0, "送不出 Ctrl+Break")
        _expect(self.child.wait(10), "送出 Ctrl+Break 後 10 秒行程還沒結束(視窗開著卡住結束流程)")
        elapsed = time.monotonic() - started
        _expect(not self.dialogs(), "行程結束後還有對話框")
        text = self.log.read_text(encoding="utf-8", errors="replace")
        _expect("Application shutdown complete" in text, "紀錄裡沒有正常收尾的訊息")
        return f"{elapsed:.2f} 秒正常結束;進行中的要求回 {request.result(5)}"

    def run_all(self) -> int:
        cases: list[tuple[str, Callable[[], str]]] = [
            ("多選兩檔(中文與空白檔名)", self.case_multi_select),
            ("資料夾", self.case_folder),
            ("取消", self.case_cancel),
            ("第二個要求", self.case_second_request),
            ("視窗開著時 /version", self.case_version_responds),
            ("TOPMOST", self.case_topmost),
            ("中斷連線", self.case_disconnect),
            ("Ctrl+Break", self.case_ctrl_break),
        ]
        failed = 0
        for name, case in cases:
            started = time.monotonic()
            try:
                detail = case()
                print(f"[ok]   {name}:{detail}(案例耗時 {time.monotonic() - started:.2f} 秒)", flush=True)
            except (AssertionError, OSError, http.client.HTTPException) as exc:
                failed += 1
                print(f"[FAIL] {name}:{exc}(案例耗時 {time.monotonic() - started:.2f} 秒)", flush=True)
                if not self.opened_on_desktop:
                    print("隱藏桌面上沒有出現過對話框,停止(不送任何操作)。")
                    return 1
                self._clear()
        print(f"{len(cases) - failed}/{len(cases)} 通過")
        return 1 if failed else 0

    def _clear(self) -> None:
        """失敗後收掉隱藏桌面上殘留的對話框,下一個案例才有乾淨的起點。"""
        for _ in range(20):
            windows = self.dialogs()
            if not windows:
                return
            for window in windows:
                _press(window, _IDCANCEL)
            time.sleep(0.2)


def _prove_desktop(desktop_path: str, work: Path) -> None:
    """先用一個什麼都不開的小行程證明 `lpDesktop` 有生效,才啟動主程式。"""
    probe = (
        "import ctypes\n"
        "from ctypes import wintypes\n"
        "u = ctypes.WinDLL('user32'); k = ctypes.WinDLL('kernel32')\n"
        "u.GetThreadDesktop.restype = wintypes.HANDLE\n"
        "u.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,"
        " wintypes.DWORD, ctypes.c_void_p]\n"
        "b = ctypes.create_unicode_buffer(256)\n"
        "u.GetUserObjectInformationW(u.GetThreadDesktop(k.GetCurrentThreadId()), 2, b, 512, None)\n"
        "print(b.value, flush=True)\n"
    )
    log = work / "probe.log"
    with log.open("wb") as out:
        child = Child([sys.executable, "-c", probe], work, dict(os.environ), desktop_path, out)
        try:
            _expect(child.wait(30), "桌面探針沒有結束")
        finally:
            child.close()
    name = log.read_text(encoding="ascii", errors="replace").strip()
    if name != DESKTOP_NAME:
        raise SetupError(f"子行程不在隱藏桌面上(讀到 {name!r});不啟動主程式")


def _healthy(port: int, child: Child) -> bool:
    if child.wait(0):
        raise SetupError("主程式提早結束")
    try:
        return _get(port, "/api/v1/health", timeout=2)[0] == 200
    except (OSError, ValueError, http.client.HTTPException):
        return False


def _child_env(data: Path, port: int) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("PKB_")}
    env.update(
        PKB_DATA_DIR=str(data), PKB_PORT=str(port), PKB_NO_BROWSER="1", PKB_MODE="", PKB_HOST="", PKB_KB_DIR=""
    )
    return env


def _check(desktop: int, desktop_path: str, exe: Path | None, work: Path) -> int:
    data, source, log = work / "data", work / "來源 資料夾", work / "server.log"
    data.mkdir()
    source.mkdir()
    for name in ("講義 甲.pdf", "會議 紀錄 乙.docx", "其他.txt"):
        (source / name).write_bytes(b"x")
    _prove_desktop(desktop_path, work)
    print(f"子行程確認在隱藏桌面 {desktop_path}", flush=True)
    if not _user32.SetThreadDesktop(desktop):  # 跨桌面不能送訊息
        raise _win_error("SetThreadDesktop")
    port = _free_port()
    command = [sys.executable, str(BACKEND / "__main__.py")] if exe is None else [str(exe)]
    cwd = BACKEND if exe is None else exe.parent
    with log.open("wb") as out:
        child = Child(command, cwd, _child_env(data, port), desktop_path, out)
        try:
            _wait_for(lambda: _healthy(port, child), 90, "健康檢查")
            status, body = _get(port, PICKER)
            _expect((status, body.get("available")) == (200, True), f"選擇視窗不可用:{status} {body}")
            print(f"主程式就緒:{'原始碼模式' if exe is None else exe},埠 {port}", flush=True)
            return Harness(child, desktop, port, source, log).run_all()
        except (SetupError, AssertionError):
            print(log.read_text(encoding="utf-8", errors="replace")[-4000:])
            raise
        finally:
            child.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="在不顯示的桌面上驗選擇視窗")
    parser.add_argument("--exe", type=Path, help="建好的執行檔;不給就測原始碼")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    exe: Path | None = None if args.exe is None else args.exe.resolve()
    if exe is not None and not exe.is_file():
        print(f"找不到執行檔:{exe}")
        return 2
    desktop = _user32.CreateDesktopW(DESKTOP_NAME, None, None, 0, _GENERIC_ALL, None)
    if not desktop:
        print(f"{_win_error('CreateDesktopW')};沒有啟動主程式")
        return 2
    work = Path(tempfile.mkdtemp(prefix="pkb-picker-check-"))
    try:
        desktop_path = f"{_object_name(_user32.GetProcessWindowStation())}\\{DESKTOP_NAME}"
        return _check(desktop, desktop_path, exe, work)
    except (SetupError, AssertionError) as exc:
        print(f"[FAIL] 準備工作:{exc}")
        return 2
    finally:
        _user32.CloseDesktop(desktop)  # 主執行緒還掛在這個桌面上時會失敗,行程結束時一併釋放
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
