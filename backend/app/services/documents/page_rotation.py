"""橫放頁的方向判斷(pdf-ocr D9):純函式,輸入是元件回傳的**全部**文字框(不過濾信心)。

🔴 要不要試轉不可用過濾後的框:橫放頁在 0 度讀出的多是低信心雜訊,但框的形狀是對的。
🔴 0 度不參加比較:引擎會把直的框自行轉 90 度再認,0 度的分數可能高過正確方向。
已知限制:正立的直排文字頁也會觸發而被轉成躺著,上下顛倒的頁不會觸發;都靠手動轉正。
"""

from collections.abc import Mapping, Sequence

from app.services.ocr.protocol import OcrBox

TALL_RATIO = 1.5  # 高 > 寬 × 這個倍數算直框
PROBE_PERCENT = 50  # 直框占比達到它才試轉


def _is_tall(box: OcrBox) -> bool:
    xs, ys = [x for x, _ in box.points], [y for _, y in box.points]
    return max(ys) - min(ys) > TALL_RATIO * (max(xs) - min(xs))


def needs_rotation_probe(boxes: Sequence[OcrBox]) -> bool:
    return bool(boxes) and sum(map(_is_tall, boxes)) * 100 >= PROBE_PERCENT * len(boxes)


def _score(boxes: Sequence[OcrBox]) -> float:
    return sum(box.score * len(box.text) for box in boxes)


def choose_rotation(results: Mapping[int, Sequence[OcrBox]]) -> int:
    """由順時針 90 與 270 度的結果選方向;同分取 90。其他角度的結果就算給了也不看。"""
    return 270 if _score(results[270]) > _score(results[90]) else 90
