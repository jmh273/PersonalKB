"""與主程式之間的訊息編解碼(design D2):每則一行 UTF-8 JSON,以 `\\n` 結尾。

主程式端的另一半是 `backend/app/services/ocr/protocol.py`;改欄位要兩邊一起改。
只用標準函式庫:本檔在匯入重套件之前就要能用。
"""

import base64
import binascii
import json
from dataclasses import dataclass
from typing import Any

from pkb_ocr.version import COMPONENT_VERSION, ENGINE_ID, PROTOCOL_VERSION

MAX_MESSAGE_BYTES = 64 * 1024 * 1024
OPERATIONS = ("recognize", "self_test")


class ProtocolError(Exception):
    """請求不受理;`code` 與訊息原樣回給主程式。"""

    def __init__(self, code: str, message: str, request_id: int | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.request_id = request_id


@dataclass(frozen=True)
class Request:
    id: int
    op: str
    image: bytes | None


def parse_request(line: bytes) -> Request:
    if len(line) > MAX_MESSAGE_BYTES:
        raise ProtocolError("bad_request", f"request exceeds {MAX_MESSAGE_BYTES} bytes")
    try:
        message = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise ProtocolError("bad_request", "request is not a line of UTF-8 JSON") from exc
    if not isinstance(message, dict):
        raise ProtocolError("bad_request", "request is not an object")
    request_id = message.get("id")
    if type(request_id) is not int:
        raise ProtocolError("bad_request", "id must be an integer")
    protocol = message.get("protocol")
    if type(protocol) is not int or protocol != PROTOCOL_VERSION:
        raise ProtocolError("unsupported_protocol", f"protocol {protocol!r}", request_id)
    op = message.get("op")
    if op not in OPERATIONS:
        raise ProtocolError("bad_request", f"unknown op {op!r}", request_id)
    if op != "recognize":
        return Request(request_id, op, None)
    return Request(request_id, op, _decode_image(message.get("image"), request_id))


def _decode_image(value: object, request_id: int) -> bytes:
    if not isinstance(value, str):
        raise ProtocolError("bad_request", "image must be a base64 string", request_id)
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ProtocolError("bad_request", "image is not valid base64", request_id) from exc


def _encode(message: dict[str, Any]) -> bytes:
    full = {"protocol": PROTOCOL_VERSION, **message}
    return json.dumps(full, ensure_ascii=False).encode("utf-8") + b"\n"


def ready_message() -> bytes:
    return _encode({"type": "ready", "component_version": COMPONENT_VERSION, "engine": ENGINE_ID})


def result_message(request_id: int, **fields: object) -> bytes:
    return _encode({"id": request_id, "type": "result", **fields})


def error_message(request_id: int | None, code: str, message: str) -> bytes:
    return _encode({"id": request_id, "type": "error", "code": code, "message": message})
