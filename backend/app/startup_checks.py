"""server 模式的啟動前檢查。

🔴 最糟的失敗形態是「忘了掛載資料目錄」:資料寫進容器自己的檔案層,一切正常,直到下一次更新映像時
整份資料庫消失。所以資料目錄 MUST 是掛載點,而且是在 migration 之前就檢查。
訊息一律英文 ASCII:它會印到 Windows 主控台與容器日誌,編碼不一致時中文會變亂碼或丟例外。
"""

import os
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path

from sqlalchemy.engine import make_url

from app.version import DATA_DIR_ENV

# 🔴 掛載點檢查的逃生口:預設關。只有在 os.path.ismount 對某個特殊的儲存設定誤判、
# 而你已確認資料目錄確實是掛載進來的,才開。開啟時仍印警告,其他檢查(存在、可寫)照做。
SKIP_MOUNT_CHECK_ENV = "PKB_SKIP_MOUNT_CHECK"

# 冒煙腳本與測試靠這段文字辨認「缺掛載而拒絕啟動」,改訊息時兩邊一起改。
NOT_A_MOUNT_MARKER = "is not a mount point"


def check_database_location(database_url: str, env: Mapping[str, str]) -> list[str]:
    """server 模式:資料庫檔 MUST 位於資料目錄之下。

    從 Windows 帶過來的 .env 可能含 DATABASE_URL(指到磁碟機路徑或相對路徑)。它在 Linux 上是相對路徑,
    資料庫會建在容器的工作目錄(映像可寫層)裡,掛載點檢查全部通過、畫面完全正常,
    直到下一次更新映像時整份資料消失。
    """
    data_dir = env.get(DATA_DIR_ENV, "").strip()
    if not data_dir:
        return []  # 沒有資料目錄時 check_server_data_dir 已經回報
    url = make_url(database_url)
    if url.drivername not in {"sqlite", "sqlite+aiosqlite"}:
        return [f"server mode only supports SQLite; DATABASE_URL driver is {url.drivername}."]
    database = url.database
    if not database or database == ":memory:":
        return ["DATABASE_URL does not point to a database file; remove it from the data directory .env."]
    db_path = Path(database)
    if not db_path.is_absolute() and not database.startswith("/"):
        return [f"DATABASE_URL points to the relative path '{database}'; remove DATABASE_URL from .env."]
    try:
        inside = db_path.resolve().is_relative_to(Path(data_dir).resolve())
    except OSError:
        inside = False
    if not inside:
        return [f"The database path '{database}' is outside the data directory; it would vanish on image update."]
    return []


def check_server_data_dir(
    env: Mapping[str, str],
    *,
    is_mount: Callable[[str], bool] = os.path.ismount,
) -> list[str]:
    """回傳不成立項目的訊息;空串列代表全部成立。

    依序檢查:有值且為絕對路徑 => 存在且為掛載點 => 可寫入。前一項不成立就不檢查後面的。
    """
    raw = env.get(DATA_DIR_ENV, "").strip()
    if not raw:
        return [DATA_DIR_ENV + " is not set. Server mode needs a data directory mounted into the container."]

    # 絕對路徑以 POSIX 與 Windows 兩種寫法都認:原始碼模式在 Windows 上開發時,Path("/data").is_absolute() 是 False。
    if not (raw.startswith("/") or Path(raw).is_absolute()):
        return [DATA_DIR_ENV + " must be an absolute path, got '" + raw + "'."]

    data_dir = Path(raw)
    if not data_dir.is_dir():
        return [f"The data directory '{raw}' does not exist. Check that compose mounts a host folder there."]

    if env.get(SKIP_MOUNT_CHECK_ENV, "").strip().lower() in ("1", "true", "yes"):
        print("[warning] " + SKIP_MOUNT_CHECK_ENV + " is set: skipping the 'data directory must be a mount point' check.")
    elif not is_mount(raw):
        return [
            "The data directory '" + raw + "' " + NOT_A_MOUNT_MARKER + ". Data would be written into the "
            "container layer and lost on the next image update. Mount a host folder there before starting."
        ]

    probe = data_dir / f".probe-{uuid.uuid4().hex}"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as exc:
        return [f"The data directory '{raw}' is not writable ({type(exc).__name__}: {exc})."]
    return []
