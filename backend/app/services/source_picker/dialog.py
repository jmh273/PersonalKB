"""Windows 的選擇視窗:ctypes 呼叫 `IFileOpenDialog`(design D1、D3)。唯一碰 Win32 的檔案。

`run` 在呼叫的執行緒開視窗並阻塞到結束;`bring_to_front`、`dismiss` 由別的執行緒操作該執行緒的視窗。
`check` 只建立並設定物件、不呼叫 `Show`,給 `--self-test` 用;它與 `run` 共用同一段建立與設定的程式。
"""

import os
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from app.services.documents.doc_scan import SUPPORTED_EXTENSIONS
from app.services.library.roles import ROLE_SUFFIX
from app.services.library.source_scan import clean_path

IS_WINDOWS = sys.platform == "win32"

Kind = Literal["documents", "recordings"]
Mode = Literal["files", "folder"]

TITLES: dict[tuple[Kind, Mode], str] = {
    ("documents", "files"): "選擇要匯入的文件",
    ("documents", "folder"): "選擇文件所在的資料夾",
    ("recordings", "files"): "選擇要匯入的錄音",
    ("recordings", "folder"): "選擇錄音所在的資料夾",
}
FILTER_NAMES: dict[Kind, str] = {"documents": "支援的文件", "recordings": "錄音檔"}


@dataclass(frozen=True)
class DialogSpec:
    kind: Kind
    mode: Mode
    initial: str = ""  # 起始位置;只在是絕對路徑且找得到時使用


class DialogError(Exception):
    """視窗開不了;訊息只含步驟與 HRESULT(進 log,不上畫面)。"""


def filter_pattern(kind: Kind) -> str:
    suffixes = SUPPORTED_EXTENSIONS if kind == "documents" else ROLE_SUFFIX.values()
    return ";".join("*" + suffix for suffix in suffixes)


def initial_folder(raw: str) -> str | None:
    """起始資料夾:只收絕對路徑,是檔案就取父資料夾;不存在或解析失敗 → None(由 Windows 決定)。

    先照讀取端點的規則去掉空白與成對雙引號:舊版記下的是使用者貼上的原樣字串。

    不往上層找:斷線的網路磁碟會每層各等一次。
    """
    try:
        text = clean_path(raw)
        if not os.path.isabs(text):
            return None
        path = os.path.normpath(text)
        if os.path.isfile(path):
            return os.path.dirname(path)
        return path if os.path.isdir(path) else None
    except (OSError, ValueError):
        return None


if IS_WINDOWS:  # pragma: no cover - 只在 Windows 載入
    import ctypes
    from ctypes import wintypes

    class _Guid(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _FilterSpec(ctypes.Structure):
        _fields_ = [("pszName", wintypes.LPCWSTR), ("pszSpec", wintypes.LPCWSTR)]

    class _FlashInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("hwnd", wintypes.HWND),
            ("dwFlags", wintypes.DWORD),
            ("uCount", wintypes.UINT),
            ("dwTimeout", wintypes.DWORD),
        ]

    _ole32 = ctypes.WinDLL("ole32")
    _shell32 = ctypes.WinDLL("shell32")
    _user32 = ctypes.WinDLL("user32")

    _ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    _ole32.CoInitializeEx.restype = ctypes.c_long
    _ole32.CoUninitialize.argtypes = []
    _ole32.CoUninitialize.restype = None
    _ole32.CLSIDFromString.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_Guid)]
    _ole32.CLSIDFromString.restype = ctypes.c_long
    _ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(_Guid),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_Guid),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _ole32.CoCreateInstance.restype = ctypes.c_long
    _ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    _ole32.CoTaskMemFree.restype = None
    _shell32.SHCreateItemFromParsingName.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        ctypes.POINTER(_Guid),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _shell32.SHCreateItemFromParsingName.restype = ctypes.c_long

    _WndEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32.EnumThreadWindows.argtypes = [wintypes.DWORD, _WndEnumProc, wintypes.LPARAM]
    _user32.EnumThreadWindows.restype = wintypes.BOOL
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.restype = ctypes.c_int
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    _user32.SetWindowPos.restype = wintypes.BOOL
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.SetForegroundWindow.restype = wintypes.BOOL
    _user32.FlashWindowEx.argtypes = [ctypes.POINTER(_FlashInfo)]
    _user32.FlashWindowEx.restype = wintypes.BOOL
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.PostMessageW.restype = wintypes.BOOL

    _CLSID_FILE_OPEN_DIALOG = "{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}"
    _IID_FILE_OPEN_DIALOG = "{D57C7288-D4AD-4768-BE02-9D969532D960}"
    _IID_SHELL_ITEM = "{43826D1E-E718-42EE-BC55-A1E261C37BFE}"

    _COINIT_APARTMENTTHREADED = 0x2
    _COINIT_DISABLE_OLE1DDE = 0x4
    _CLSCTX_INPROC_SERVER = 0x1
    _HRESULT_CANCELLED = 0x800704C7
    _SIGDN_FILESYSPATH = 0x80058000

    _FOS_NOCHANGEDIR = 0x8
    _FOS_PICKFOLDERS = 0x20
    _FOS_FORCEFILESYSTEM = 0x40
    _FOS_ALLOWMULTISELECT = 0x200
    _FOS_PATHMUSTEXIST = 0x800
    _FOS_FILEMUSTEXIST = 0x1000

    # vtable 索引(IUnknown 0~2 之後依 shobjidl_core.h 的宣告順序)
    _RELEASE = 2
    _DIALOG_SHOW = 3
    _DIALOG_SET_FILE_TYPES = 4
    _DIALOG_SET_OPTIONS = 9
    _DIALOG_GET_OPTIONS = 10
    _DIALOG_SET_FOLDER = 12
    _DIALOG_SET_TITLE = 17
    _DIALOG_GET_RESULTS = 27
    _ARRAY_GET_COUNT = 7
    _ARRAY_GET_ITEM_AT = 8
    _ITEM_GET_DISPLAY_NAME = 5

    _DIALOG_CLASS = "#32770"
    _HWND_TOPMOST = -1
    _SWP_NOSIZE = 0x1
    _SWP_NOMOVE = 0x2
    _FLASHW_ALL = 0x3
    _FLASHW_TIMERNOFG = 0xC
    _WM_COMMAND = 0x111
    _IDCANCEL = 2

    def _checked(result: int, step: str) -> None:
        if result < 0:
            raise DialogError(f"{step} failed (HRESULT 0x{result & 0xFFFFFFFF:08X})")

    def _method(pointer: ctypes.c_void_p, index: int, *argtypes: Any) -> Callable[..., int]:
        """COM 介面的第 `index` 個方法;回傳 HRESULT(Release 回傳剩餘參考數)。"""
        vtable = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        function = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtable[index])

        def call(*args: Any) -> int:
            return int(function(pointer, *args))

        return call

    def _release(pointer: ctypes.c_void_p) -> None:
        if pointer:
            _method(pointer, _RELEASE)()

    def _guid(text: str) -> _Guid:
        guid = _Guid()
        _checked(_ole32.CLSIDFromString(text, ctypes.byref(guid)), "CLSIDFromString")
        return guid

    def _set_folder(dialog: ctypes.c_void_p, folder: str) -> None:
        """起始位置設不成不算錯:由 Windows 決定。"""
        item = ctypes.c_void_p()
        iid = _guid(_IID_SHELL_ITEM)
        if _shell32.SHCreateItemFromParsingName(folder, None, ctypes.byref(iid), ctypes.byref(item)) < 0:
            return
        try:
            _method(dialog, _DIALOG_SET_FOLDER, ctypes.c_void_p)(item)
        finally:
            _release(item)

    def _configure(dialog: ctypes.c_void_p, spec: DialogSpec) -> None:
        options = wintypes.DWORD()
        get_options = _method(dialog, _DIALOG_GET_OPTIONS, ctypes.POINTER(wintypes.DWORD))
        _checked(get_options(ctypes.byref(options)), "GetOptions")
        flags = options.value | _FOS_FORCEFILESYSTEM | _FOS_NOCHANGEDIR | _FOS_PATHMUSTEXIST
        if spec.mode == "folder":
            flags |= _FOS_PICKFOLDERS
        else:
            flags |= _FOS_FILEMUSTEXIST | _FOS_ALLOWMULTISELECT
        _checked(_method(dialog, _DIALOG_SET_OPTIONS, wintypes.DWORD)(flags), "SetOptions")
        if spec.mode == "files":
            filters = (_FilterSpec * 1)(_FilterSpec(FILTER_NAMES[spec.kind], filter_pattern(spec.kind)))
            set_types = _method(dialog, _DIALOG_SET_FILE_TYPES, wintypes.UINT, ctypes.POINTER(_FilterSpec))
            _checked(set_types(1, filters), "SetFileTypes")
        set_title = _method(dialog, _DIALOG_SET_TITLE, wintypes.LPCWSTR)
        _checked(set_title(TITLES[(spec.kind, spec.mode)]), "SetTitle")
        folder = initial_folder(spec.initial)
        if folder is not None:
            _set_folder(dialog, folder)

    def _path_of(item: ctypes.c_void_p) -> str:
        text = ctypes.c_void_p()
        get_name = _method(item, _ITEM_GET_DISPLAY_NAME, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))
        _checked(get_name(_SIGDN_FILESYSPATH, ctypes.byref(text)), "GetDisplayName")
        try:
            return ctypes.wstring_at(text)
        finally:
            _ole32.CoTaskMemFree(text)

    def _results(dialog: ctypes.c_void_p) -> list[str]:
        array = ctypes.c_void_p()
        get_results = _method(dialog, _DIALOG_GET_RESULTS, ctypes.POINTER(ctypes.c_void_p))
        _checked(get_results(ctypes.byref(array)), "GetResults")
        try:
            count = wintypes.DWORD()
            get_count = _method(array, _ARRAY_GET_COUNT, ctypes.POINTER(wintypes.DWORD))
            _checked(get_count(ctypes.byref(count)), "GetCount")
            get_item = _method(array, _ARRAY_GET_ITEM_AT, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))
            paths: list[str] = []
            for index in range(count.value):
                item = ctypes.c_void_p()
                _checked(get_item(index, ctypes.byref(item)), "GetItemAt")
                try:
                    paths.append(_path_of(item))
                finally:
                    _release(item)
            return paths
        finally:
            _release(array)

    def _show(dialog: ctypes.c_void_p) -> list[str] | None:
        """視窗的訊息迴圈由 `Show` 自己跑;取消 → None。"""
        result = _method(dialog, _DIALOG_SHOW, wintypes.HWND)(None)
        if result & 0xFFFFFFFF == _HRESULT_CANCELLED:
            return None
        _checked(result, "Show")
        return _results(dialog)

    def _set_dpi_awareness() -> None:
        setter = getattr(_user32, "SetThreadDpiAwarenessContext", None)
        if setter is None:  # 舊版 Windows 沒有:只是高 DPI 下會模糊
            return
        setter.argtypes = [ctypes.c_void_p]
        setter.restype = ctypes.c_void_p
        setter(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2

    def _with_dialog(spec: DialogSpec, action: Callable[[ctypes.c_void_p], list[str] | None]) -> list[str] | None:
        _set_dpi_awareness()
        flags = _COINIT_APARTMENTTHREADED | _COINIT_DISABLE_OLE1DDE
        _checked(_ole32.CoInitializeEx(None, flags), "CoInitializeEx")
        try:
            dialog = ctypes.c_void_p()
            clsid, iid = _guid(_CLSID_FILE_OPEN_DIALOG), _guid(_IID_FILE_OPEN_DIALOG)
            created = _ole32.CoCreateInstance(
                ctypes.byref(clsid), None, _CLSCTX_INPROC_SERVER, ctypes.byref(iid), ctypes.byref(dialog)
            )
            _checked(created, "CoCreateInstance")
            try:
                _configure(dialog, spec)
                return action(dialog)
            finally:
                _release(dialog)
        finally:
            _ole32.CoUninitialize()

    def _dialog_windows(thread_id: int) -> list[int]:
        """該執行緒看得到的對話框(含疊在上面的訊息框)。"""
        found: list[int] = []

        def visit(window: int, _param: int) -> bool:
            name = ctypes.create_unicode_buffer(32)
            _user32.GetClassNameW(window, name, len(name))
            if name.value == _DIALOG_CLASS and _user32.IsWindowVisible(window):
                found.append(window)
            return True

        _user32.EnumThreadWindows(thread_id, _WndEnumProc(visit), 0)
        return found


def run(spec: DialogSpec) -> list[str] | None:
    """在呼叫的執行緒開視窗,阻塞到結束;取消回 None,失敗丟 DialogError。"""
    if not IS_WINDOWS:
        raise DialogError("file dialogs are only available on Windows")
    return _with_dialog(spec, _show)


def bring_to_front(thread_id: int) -> bool:
    """把該執行緒的視窗設成最上層並嘗試取得焦點;拿不到就閃工作列。視窗還沒出現 → False。"""
    if not IS_WINDOWS:
        return False
    windows = _dialog_windows(thread_id)
    for window in windows:
        _user32.SetWindowPos(window, _HWND_TOPMOST, 0, 0, 0, 0, _SWP_NOMOVE | _SWP_NOSIZE)
        if not _user32.SetForegroundWindow(window):
            flash = _FlashInfo(ctypes.sizeof(_FlashInfo), window, _FLASHW_ALL | _FLASHW_TIMERNOFG, 0, 0)
            _user32.FlashWindowEx(ctypes.byref(flash))
    return bool(windows)


def dismiss(thread_id: int) -> None:
    """對該執行緒的每個對話框送「取消」。視窗可能還沒建立,呼叫端要重複送到執行緒結束。"""
    if not IS_WINDOWS:
        return
    for window in _dialog_windows(thread_id):
        _user32.PostMessageW(window, _WM_COMMAND, _IDCANCEL, 0)


def check() -> None:
    """兩種模式各建立一次物件、設好選項與篩選後釋放,不呼叫 `Show`;失敗丟 DialogError。"""
    if not IS_WINDOWS:
        raise DialogError("file dialogs are only available on Windows")
    failures: list[BaseException] = []

    def work() -> None:  # 自己的執行緒:不動呼叫端執行緒的 COM 與 DPI 設定
        try:
            modes: tuple[Mode, ...] = ("files", "folder")
            for mode in modes:
                _with_dialog(DialogSpec("documents", mode), lambda _dialog: None)
        except BaseException as exc:  # noqa: BLE001 - 交回呼叫端
            failures.append(exc)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join()
    if failures:
        raise failures[0]
