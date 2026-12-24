"""主程式內寫死的元件下載資訊(design D8)。

🔴 沒有任何環境變數、設定鍵或命令列旗標能改這裡的值。
🔴 只准用標準函式庫:`tools/check_component_pin.py` 單獨匯入本檔,那時沒有裝任何相依。
`OCR_PIN` 只能在元件發佈後、使用者同意下填入正式值;空著時「元件」頁籤顯示尚未提供下載。
"""

from dataclasses import dataclass

DOWNLOAD_BASE = "https://github.com/jmh273/PersonalKB/releases/download"
MIN_COMPONENT_VERSION = 1
SUPPORTED_PROTOCOLS = frozenset({1})


@dataclass(frozen=True)
class ComponentPin:
    component_version: int
    sha256: str
    zip_bytes: int
    # tag、檔名、網址都由 component_version 推導,不是欄位,沒有地方可以填錯網址


OCR_PIN: ComponentPin | None = ComponentPin(
    component_version=1,
    sha256="ff58eae170d56995e4c8bf164c6107b2bb856202b8b74870fb8b51f4a53dcbb4",
    zip_bytes=93355949,
)


def release_tag(component_version: int) -> str:
    return f"ocr-v{component_version}"


def asset_name(component_version: int) -> str:
    return f"pkb-ocr-v{component_version}-windows-x64.zip"


def download_url(component_version: int) -> str:
    return f"{DOWNLOAD_BASE}/{release_tag(component_version)}/{asset_name(component_version)}"
