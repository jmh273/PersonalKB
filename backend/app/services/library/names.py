"""名稱規則與撞名處理(純函式)。"""

from collections.abc import Iterable

MAX_NAME_LENGTH = 100
FORBIDDEN_CHARS = '<>:"/\\|?*'
RESERVED_DEVICE_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{n}" for n in range(1, 10)}
    | {f"LPT{n}" for n in range(1, 10)}
)


class InvalidNameError(ValueError):
    """名稱不合格;訊息是一句話說明違反哪一條規則。"""


def validate_category_name(raw: str) -> str:
    """回傳去頭尾空白後的名稱;不合格丟 InvalidNameError。"""
    name = raw.strip()
    if not name:
        raise InvalidNameError("名稱不能是空白")
    if len(name) > MAX_NAME_LENGTH:
        raise InvalidNameError(f"名稱不能超過 {MAX_NAME_LENGTH} 個字")
    if any(ch in FORBIDDEN_CHARS or ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise InvalidNameError('名稱含不能用的字元(不能有 < > : " / \\ | ? * 或控制字元)')
    if name.startswith("."):
        raise InvalidNameError("名稱不能以「.」開頭")
    if name.endswith("."):
        raise InvalidNameError("名稱不能以「.」結尾")
    if name.split(".")[0].rstrip().upper() in RESERVED_DEVICE_NAMES:
        raise InvalidNameError("名稱是 Windows 保留的裝置名稱,不能使用")
    return name


def name_key(name: str) -> str:
    """不分大小寫的比對鍵(SQLite 的 NOCASE 只處理 ASCII,所以在應用層算)。"""
    return name.casefold()


def unique_title(base: str, taken_keys: Iterable[str]) -> str:
    """base 沒有撞名就回 base;否則依序試「base (2)」「base (3)」…。比對不分大小寫。

    taken_keys 是已被占用標題的 name_key(casefold)。
    """
    taken = set(taken_keys)
    if name_key(base) not in taken:
        return base
    number = 2
    while name_key(f"{base} ({number})") in taken:
        number += 1
    return f"{base} ({number})"
