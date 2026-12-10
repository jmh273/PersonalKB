"""執行模式。

- `desktop`:本機(Windows 打包版或開發機),預設。
- `server`:NAS 上的容器。啟動前多一組檢查(資料目錄必須是掛載點等)、掛 Host 標頭允許清單、不開瀏覽器。

🔴 無法辨識的值 MUST 拒絕啟動,MUST NOT 回落成任何一個模式 —— 回落會讓 server 模式靜默變成 desktop 行為,
這是「畫面正常而資料走錯地方」的形態。
"""

from enum import StrEnum

MODE_ENV = "PKB_MODE"


class Mode(StrEnum):
    DESKTOP = "desktop"
    SERVER = "server"


class InvalidModeError(ValueError):
    """執行模式的值無法辨識。"""


ACCEPTED_MODES: tuple[str, ...] = tuple(mode.value for mode in Mode)


def parse_mode(raw: str | None) -> Mode:
    """空 => desktop;不分大小寫、去頭尾空白;無法辨識 => 拋 InvalidModeError。"""
    if raw is None:
        return Mode.DESKTOP
    cleaned = raw.strip().lower()
    if not cleaned:
        return Mode.DESKTOP
    for mode in Mode:
        if mode.value == cleaned:
            return mode
    accepted = ", ".join(ACCEPTED_MODES)
    raise InvalidModeError("Unrecognized run mode '" + raw.strip() + "' (" + MODE_ENV + "). Accepted: " + accepted + ".")


def current_mode() -> Mode:
    """目前行程的執行模式(讀設定)。啟動時已驗證過;執行期仍無法辨識會拋例外而不是靜默回落。"""
    from app.config import settings

    return parse_mode(settings.MODE)
