"""自測(design D13):辨識隨附的自製圖,另以空白圖確認不會無中生有。

🔴 模組層只用標準函式庫:`tools/smoke_packaged.py` 單獨載入本檔取預期文字。
"""

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pkb_ocr.engine import Engine

EXPECTED_LINES = ("辨識元件自我測試", "今天下午三點在圖書館開會")
SELFTEST_IMAGE = Path(__file__).resolve().parent / "assets" / "selftest.png"


def run(engine: "Engine") -> list[str]:
    """回傳差異說明;空清單表示通過。"""
    import cv2
    import numpy as np

    problems: list[str] = []
    found = [
        box.text.replace(" ", "") for box in engine.recognize(SELFTEST_IMAGE.read_bytes()).boxes
    ]
    if found != list(EXPECTED_LINES):
        problems.append(f"expected {list(EXPECTED_LINES)}, got {found}")
    ok, blank = cv2.imencode(".png", np.full((600, 800, 3), 255, np.uint8))
    assert ok
    extra = [box.text for box in engine.recognize(blank.tobytes()).boxes]
    if extra:
        problems.append(f"the blank image produced text: {extra}")
    return problems
