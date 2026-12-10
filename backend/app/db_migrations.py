"""啟動時把資料庫 schema 升級到最新版本。

開發環境可以手動 `alembic upgrade head`,但打包版沒有 alembic 命令列:使用者安裝目錄裡的舊資料庫
不會自動長出新欄位,ORM 一查就整站 500。因此進入點在啟動伺服器前以程式化方式跑一次 upgrade。
🔴 打包版「不會自己跑 migration」是打包器專屬的失敗形態:開發模式正常、只有打包版壞,
而健康檢查端點會吞掉資料庫例外仍回 ok —— 所以冒煙 MUST 做「建立資料再讀回」。
"""

from __future__ import annotations

import sys

from alembic.config import Config

from alembic import command
from app.version import resource_path


def alembic_config() -> Config:
    """建立可在原始碼與 PyInstaller 兩種模式下都指得到 migration 的設定。"""
    config = Config(str(resource_path("alembic.ini")))
    # alembic.ini 內的 %(here)s 在凍結後會指向 _MEIPASS,這裡明確指定以免歧義。
    config.set_main_option("script_location", str(resource_path("alembic")))
    return config


def upgrade_database() -> bool:
    """升級到 head。回傳是否成功。

    失敗時不中斷啟動:讓伺服器照常起來,使用者至少能看到畫面與錯誤訊息,
    而不是連按兩下後視窗一閃就消失、無從診斷。失敗訊息印到 stderr。
    """
    try:
        command.upgrade(alembic_config(), "head")
    except Exception as exc:  # noqa: BLE001 - 啟動流程不因升級失敗而中斷
        print(f"[migration] database upgrade failed: {exc}", file=sys.stderr)
        return False
    return True
