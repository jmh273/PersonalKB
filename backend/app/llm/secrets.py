"""金鑰加密:Windows DPAPI(ctypes 呼叫 crypt32 的 CryptProtectData / CryptUnprotectData,design D14)。

綁目前登入的 Windows 使用者。存進資料庫的是 `{"dpapi": "<base64>"}`。
非 Windows 沒有 DPAPI:`protect_key` 丟錯、不存明文(本專案只發 Windows 版)。
解不開(換了 Windows 帳戶、資料毀損)丟 `KeyUnreadableError`,呼叫端據此顯示「金鑰無法解開」。
DPAPI 呼叫照 ReplyMocs `llm/secrets.py`,描述字串改 `"PersonalKB"`。
"""

import base64
import sys
from typing import Any

IS_WINDOWS = sys.platform == "win32"


class KeyUnsupportedError(Exception):
    """這個平台不支援加密保存金鑰;訊息是給使用者看的原因。"""


class KeyUnreadableError(Exception):
    """已存的金鑰解不開。"""


if IS_WINDOWS:  # pragma: no cover - 只在 Windows 載入
    import ctypes
    from ctypes import wintypes

    class _DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _CRYPTPROTECT_UI_FORBIDDEN = 0x1

    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _blob(data: bytes) -> tuple[_DataBlob, Any]:
        buf = ctypes.create_string_buffer(data, len(data))
        return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _take(blob: _DataBlob) -> bytes:
        try:
            return ctypes.string_at(blob.pbData, blob.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(blob.pbData, ctypes.c_void_p))

    def _protect(data: bytes) -> bytes:
        src, _keep = _blob(data)
        out = _DataBlob()
        if not _crypt32.CryptProtectData(
            ctypes.byref(src),
            "PersonalKB",
            None,
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out),
        ):
            raise OSError("CryptProtectData failed")  # 不帶任何資料內容
        return _take(out)

    def _unprotect(data: bytes) -> bytes:
        src, _keep = _blob(data)
        out = _DataBlob()
        if not _crypt32.CryptUnprotectData(
            ctypes.byref(src),
            None,
            None,
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out),
        ):
            raise OSError("CryptUnprotectData failed")
        return _take(out)


def protect_key(key: str) -> dict[str, str]:
    if not IS_WINDOWS:
        raise KeyUnsupportedError("這個平台不支援加密保存金鑰")
    return {"dpapi": base64.b64encode(_protect(key.encode("utf-8"))).decode("ascii")}


def unprotect_key(stored: object) -> str:
    """讀回金鑰;格式不對或解不開(OSError、base64 錯、UTF-8 錯)丟 KeyUnreadableError。"""
    if not IS_WINDOWS or not isinstance(stored, dict) or "dpapi" not in stored:
        raise KeyUnreadableError("金鑰無法解開")
    try:
        key = _unprotect(base64.b64decode(stored["dpapi"])).decode("utf-8")
    except (OSError, ValueError, TypeError) as exc:  # UnicodeDecodeError、binascii.Error 都是 ValueError
        raise KeyUnreadableError("金鑰無法解開") from exc
    if not key:
        raise KeyUnreadableError("金鑰無法解開")
    return key
