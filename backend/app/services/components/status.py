"""讀描述檔、判定元件狀態(design D7、D11、D12)。每次都讀磁碟:手動安裝與手動刪除不需重啟就看得到。"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from app.services.components import component_files, pins

COMPONENT_ID = "ocr"
DISPLAY_NAME = "PDF 文字辨識"
EXECUTABLE = "pkb-ocr.exe"
DESCRIPTOR = "component.json"
PLATFORM = sys.platform  # 測試替換點

REASON_UNSUPPORTED = "只支援 Windows 版"
REASON_NOT_OFFERED = "尚未提供下載"
REASON_BROKEN = "元件檔案不完整,請重新下載"
REASON_TOO_OLD = "這個版本的程式需要較新的元件,請按「更新」"
REASON_TOO_NEW = "元件比程式新,請先更新程式"


@dataclass(frozen=True)
class Descriptor:
    component_version: int
    protocol: int


@dataclass(frozen=True)
class ComponentStatus:
    state: str  # unsupported、not_installed、installed、incompatible、broken
    installed_version: int | None = None
    action: str | None = None  # install、update、None;按不按得下去(`available`)由 installer 決定
    reason: str | None = None


def is_supported() -> bool:
    return PLATFORM == "win32"


def read_descriptor(folder: Path) -> Descriptor | None:
    """讀不到、格式不對或不是這個元件 → None。"""
    try:
        data = json.loads((folder / DESCRIPTOR).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.get("name") != COMPONENT_ID:
        return None
    version, protocol = data.get("component_version"), data.get("protocol")
    if type(version) is not int or type(protocol) is not int:
        return None
    return Descriptor(version, protocol)


def detect() -> ComponentStatus:
    if not is_supported():
        return ComponentStatus("unsupported", action="install", reason=REASON_UNSUPPORTED)
    folder = component_files.install_dir()
    if not folder.exists():
        reason = REASON_NOT_OFFERED if pins.OCR_PIN is None else None
        return ComponentStatus("not_installed", action="install", reason=reason)
    descriptor = read_descriptor(folder)
    if descriptor is None or not (folder / EXECUTABLE).is_file():
        return ComponentStatus("broken", action="install", reason=REASON_BROKEN)
    version = descriptor.component_version
    if descriptor.protocol > max(pins.SUPPORTED_PROTOCOLS):
        return ComponentStatus("incompatible", version, reason=REASON_TOO_NEW)
    if version < pins.MIN_COMPONENT_VERSION or descriptor.protocol not in pins.SUPPORTED_PROTOCOLS:
        return ComponentStatus("incompatible", version, "update", REASON_TOO_OLD)
    return ComponentStatus("installed", version)
