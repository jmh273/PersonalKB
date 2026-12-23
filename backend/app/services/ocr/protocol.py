"""主程式與 OCR 元件之間的訊息編解碼與型別(design D2)。純函式,不碰行程與檔案。

每則一行 UTF-8 JSON、以 `\\n` 結尾、帶整數的協定版本。自行編解碼位元組,不靠主控台碼頁。
"""

import base64
import json
from dataclasses import dataclass
from typing import Any

from app.services.components import pins

PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 64 * 1024 * 1024


class OcrFailedError(Exception):
    """辨識失敗;`code`:start_failed、timeout、crashed、bad_reply、bad_image、internal。"""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


@dataclass(frozen=True)
class Ready:
    protocol: int
    component_version: int
    engine: str


@dataclass(frozen=True)
class OcrBox:
    points: tuple[tuple[float, float], ...]
    text: str
    score: float


@dataclass(frozen=True)
class OcrPage:
    width: int
    height: int
    boxes: tuple[OcrBox, ...]
    engine: str


def encode_request(request_id: int, op: str, image: bytes | None = None) -> bytes:
    message: dict[str, Any] = {"protocol": PROTOCOL_VERSION, "id": request_id, "op": op}
    if image is not None:
        message["image"] = base64.b64encode(image).decode("ascii")
    line = json.dumps(message).encode("utf-8") + b"\n"
    if len(line) > MAX_MESSAGE_BYTES:
        raise OcrFailedError("bad_image", f"request is {len(line)} bytes")
    return line


def _bad(detail: str) -> OcrFailedError:
    return OcrFailedError("bad_reply", detail)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def parse_message(line: bytes) -> dict[str, Any]:
    """一行 → 訊息;不是 JSON 物件、協定版本不支援或缺 `type` 一律 bad_reply。"""
    if not line.endswith(b"\n"):
        raise _bad("line is truncated or too long")
    try:
        message = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _bad(f"not JSON: {line[:200]!r}") from exc
    if not isinstance(message, dict) or not isinstance(message.get("type"), str):
        raise _bad("not a message object")
    protocol = message.get("protocol")
    if not _is_int(protocol) or protocol not in pins.SUPPORTED_PROTOCOLS:
        raise _bad(f"unsupported protocol {protocol!r}")
    return message


def parse_ready(line: bytes) -> Ready:
    message = parse_message(line)
    version, engine = message.get("component_version"), message.get("engine")
    if message["type"] != "ready" or not _is_int(version) or not isinstance(engine, str):
        raise _bad("not a ready message")
    return Ready(int(message["protocol"]), int(str(version)), engine)


def parse_reply(line: bytes, request_id: int) -> dict[str, Any]:
    """回應必須對得上請求的 id;元件回的錯誤在這裡轉成 OcrFailedError。"""
    message = parse_message(line)
    if message.get("id") != request_id:
        raise _bad(f"reply id {message.get('id')!r}, expected {request_id}")
    if message["type"] == "error":
        code = "bad_image" if message.get("code") == "bad_image" else "internal"
        raise OcrFailedError(code, f"{message.get('code')}: {message.get('message')}")
    if message["type"] != "result":
        raise _bad(f"unexpected type {message['type']!r}")
    return message


def _parse_box(raw: object) -> OcrBox:
    if not isinstance(raw, dict):
        raise _bad("box is not an object")
    points, text, score = raw.get("points"), raw.get("text"), raw.get("score")
    if not isinstance(text, str) or not _is_number(score) or not isinstance(points, list):
        raise _bad("box fields are wrong")
    if len(points) != 4 or not all(
        isinstance(p, list) and len(p) == 2 and all(_is_number(v) for v in p) for p in points
    ):
        raise _bad("box needs four points")
    return OcrBox(tuple((float(x), float(y)) for x, y in points), text, float(str(score)))


def parse_page(message: dict[str, Any], engine: str) -> OcrPage:
    width, height, boxes = message.get("width"), message.get("height"), message.get("boxes")
    if not _is_int(width) or not _is_int(height) or not isinstance(boxes, list):
        raise _bad("result fields are wrong")
    return OcrPage(int(str(width)), int(str(height)), tuple(_parse_box(b) for b in boxes), engine)
