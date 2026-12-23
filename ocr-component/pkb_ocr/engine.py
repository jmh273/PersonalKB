"""RapidOCR 的設定與呼叫(design D3)。匯入本檔就會載入重套件。"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import rapidocr
from rapidocr import EngineType, ModelType, OCRVersion, RapidOCR

# 🔴 一定明給 model_path:沒給時,模型缺檔或雜湊不符,套件會自己上網下載。
MODEL_DIR = Path(rapidocr.__file__).resolve().parent / "models"
MODELS = {"Det": "PP-OCRv6_det_small.onnx", "Rec": "PP-OCRv6_rec_small.onnx"}


class BadImageError(Exception):
    """送來的位元組解不成圖片。"""


class MissingModelError(Exception):
    """隨附模型不見了;訊息指名檔案。"""


@dataclass(frozen=True)
class Box:
    points: tuple[tuple[float, float], ...]
    text: str
    score: float


@dataclass(frozen=True)
class Page:
    width: int
    height: int
    boxes: tuple[Box, ...]


def _decode(data: bytes) -> "np.ndarray[Any, np.dtype[np.uint8]]":
    # 解位元組而不讀路徑:cv2.imread 在 Windows 讀不了非 ASCII 路徑。
    try:
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    except cv2.error as exc:
        raise BadImageError(f"cannot decode the image: {exc}") from exc
    if image is None:
        raise BadImageError("cannot decode the image")
    return np.asarray(image, dtype=np.uint8)


class Engine:
    def __init__(self, ocr: RapidOCR) -> None:
        self._ocr = ocr

    def recognize(self, data: bytes) -> Page:
        image = _decode(data)
        # 不在呼叫時傳參數:傳入值會留在引擎上影響下一次。
        found: Any = self._ocr(image)
        height, width = image.shape[:2]
        if found.boxes is None:  # 沒有文字的圖
            return Page(width, height, ())
        boxes = tuple(
            Box(
                tuple((round(float(x), 1), round(float(y), 1)) for x, y in points),
                str(text),
                min(max(float(score), 0.0), 1.0),
            )
            for points, text, score in zip(found.boxes, found.txts, found.scores, strict=True)
        )
        return Page(width, height, boxes)


def _params(threads: int) -> dict[str, Any]:
    params: dict[str, Any] = {
        "Global.use_cls": False,
        # 低信心的行也全部回傳,門檻由主程式決定。
        "Global.text_score": 0.0,
        "Global.log_level": "error",
        "EngineConfig.onnxruntime.intra_op_num_threads": threads,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    }
    for stage, name in MODELS.items():
        params[f"{stage}.engine_type"] = EngineType.ONNXRUNTIME
        params[f"{stage}.ocr_version"] = OCRVersion.PPOCRV6
        params[f"{stage}.model_type"] = ModelType.SMALL
        params[f"{stage}.model_path"] = str(MODEL_DIR / name)
    return params


def create_engine(threads: int) -> Engine:
    for name in MODELS.values():
        if not (MODEL_DIR / name).is_file():
            raise MissingModelError(f"model file is missing: {MODEL_DIR / name}")
    return Engine(RapidOCR(params=_params(threads)))
