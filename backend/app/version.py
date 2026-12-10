import os
import sys
from pathlib import Path

DEFAULT_VERSION = "0.0.0-dev"

# 🔴 只認行程環境變數,不讀 .env:.env 的位置本身就由 runtime_path() 決定,雞生蛋。
DATA_DIR_ENV = "PKB_DATA_DIR"


def resource_path(name: str) -> Path:
    """隨附的**唯讀**資源(靜態檔、migration 腳本、版本檔)。

    原始碼模式在 backend/ 旁;PyInstaller 凍結後在 _MEIPASS(onedir 為 _internal/)。
    🔴 MUST NOT 拿它放會被寫入的東西,也 MUST NOT 用 `__file__` 另算一份:
    凍結後 `__file__` 指進打包目錄,與開發模式的相對關係不同。
    """
    bundle_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return bundle_dir / name


def runtime_path(name: str) -> Path:
    """使用者**可寫**的執行期資料(資料庫、.env、快照)。

    資料目錄環境變數有值時一律以它為根(容器 / 測試 / 冒煙用);凍結後在執行檔旁;原始碼模式在 backend/ 旁。
    """
    data_dir = os.environ.get(DATA_DIR_ENV, "").strip()
    if data_dir:
        return Path(data_dir) / name
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / name
    return Path(__file__).resolve().parents[1] / name


def runtime_version() -> str:
    try:
        version = resource_path("_version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return DEFAULT_VERSION
    return version or DEFAULT_VERSION


# 版號的單一來源是 git tag:打包與映像建置時寫進 _version.txt,這裡只讀它,其餘處一律引用 VERSION。
VERSION = runtime_version()
