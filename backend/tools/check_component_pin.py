"""主程式發版守門:元件釘選值不是空的、形狀正確、指向官方位置(design D8)。

用法(在 repo 任何位置):`python backend/tools/check_component_pin.py`。只用標準函式庫,
不需要安裝相依。全部問題列出後以非零結束。輸出只用 ASCII:CI 主控台的碼頁不一定是 UTF-8。

本檔自己寫一份官方下載位置的字面值:拿 `pins` 的值跟 `pins` 的值比,什麼都擋不住。
真正的雜湊對不對由 `scripts/smoke_windows.ps1 -Stage Component` 實際下載來驗。
"""

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

OFFICIAL_BASE = "https://github.com/jmh273/PersonalKB/releases/download"
PINS = Path(__file__).resolve().parents[1] / "app" / "services" / "components" / "pins.py"
MIN_ZIP_BYTES = 10 * 1024 * 1024  # 實測約 105 MB
MAX_ZIP_BYTES = 600 * 1024 * 1024
MIN_DISTINCT_HEX = 8


def load_pins() -> ModuleType:
    """以檔案路徑載入,不經過 `app` 套件。"""
    spec = importlib.util.spec_from_file_location("component_pins", PINS)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass 需要查得到自己的模組
    spec.loader.exec_module(module)
    return module


def problems(pins: ModuleType) -> list[str]:
    found: list[str] = []
    if pins.DOWNLOAD_BASE != OFFICIAL_BASE:
        found.append(f"[PIN-URL] DOWNLOAD_BASE is {pins.DOWNLOAD_BASE!r}, expected {OFFICIAL_BASE!r}")
    pin = pins.OCR_PIN
    if pin is None:
        found.append("[PIN-EMPTY] OCR_PIN is None: publish the component and fill in the pin first")
        return found
    if pin.component_version < pins.MIN_COMPONENT_VERSION:
        found.append(
            f"[PIN-VERSION] component_version {pin.component_version} is lower than "
            f"MIN_COMPONENT_VERSION {pins.MIN_COMPONENT_VERSION}"
        )
    if not re.fullmatch(r"[0-9a-f]{64}", pin.sha256) or len(set(pin.sha256)) < MIN_DISTINCT_HEX:
        found.append(f"[PIN-SHA] sha256 is not a real lowercase SHA-256: {pin.sha256!r}")
    if not MIN_ZIP_BYTES <= pin.zip_bytes <= MAX_ZIP_BYTES:
        found.append(f"[PIN-SIZE] zip_bytes {pin.zip_bytes} is not a plausible size")
    return found


def main(pins: ModuleType | None = None) -> int:
    found = problems(load_pins() if pins is None else pins)
    for line in found:
        print(line)
    if not found:
        print("component pin ok")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
