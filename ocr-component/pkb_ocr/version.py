"""元件版本的單一來源(design D1)。發佈 tag 是 `ocr-v<COMPONENT_VERSION>`(`tools/check_tag.py` 檢查)。

🔴 只准用標準函式庫:`check_tag.py` 單獨載入本檔,那時沒有裝任何相依。
"""

COMPONENT_VERSION = 1
PROTOCOL_VERSION = 1
ENGINE_ID = "rapidocr-3.10.1/PP-OCRv6-small"
