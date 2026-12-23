import base64
import json

import pytest

from pkb_ocr import protocol
from pkb_ocr.protocol import ProtocolError


def line(**message: object) -> bytes:
    return json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"


def refuse(raw: bytes) -> ProtocolError:
    with pytest.raises(ProtocolError) as caught:
        protocol.parse_request(raw)
    return caught.value


def test_recognize_request_carries_the_image_bytes() -> None:
    image = bytes(range(256))
    request = protocol.parse_request(
        line(protocol=1, id=7, op="recognize", image=base64.b64encode(image).decode("ascii"))
    )
    assert (request.id, request.op, request.image) == (7, "recognize", image)


def test_self_test_request_has_no_image() -> None:
    request = protocol.parse_request(line(protocol=1, id=8, op="self_test"))
    assert (request.id, request.op, request.image) == (8, "self_test", None)


def test_chinese_text_round_trips_as_utf8() -> None:
    raw = protocol.result_message(3, boxes=[{"text": "辨識元件 简体"}])
    assert raw.endswith(b"\n") and raw.count(b"\n") == 1
    assert "辨識元件 简体".encode() in raw
    assert json.loads(raw.decode("utf-8")) == {
        "protocol": 1,
        "id": 3,
        "type": "result",
        "boxes": [{"text": "辨識元件 简体"}],
    }


def test_ready_message_fields() -> None:
    assert json.loads(protocol.ready_message()) == {
        "protocol": 1,
        "type": "ready",
        "component_version": 1,
        "engine": "rapidocr-3.10.1/PP-OCRv6-small",
    }


def test_error_message_fields() -> None:
    assert json.loads(protocol.error_message(None, "bad_request", "nope")) == {
        "protocol": 1,
        "id": None,
        "type": "error",
        "code": "bad_request",
        "message": "nope",
    }


@pytest.mark.parametrize(
    "raw",
    [
        b"not json\n",
        b"\xff\xfe\n",
        b"[1]\n",
        line(protocol=1, op="self_test"),
        line(protocol=1, id="7", op="self_test"),
        line(protocol=1, id=7, op="format_disk"),
        line(protocol=1, id=7, op="recognize"),
        line(protocol=1, id=7, op="recognize", image="@@@"),
    ],
)
def test_malformed_requests_are_bad_requests(raw: bytes) -> None:
    assert refuse(raw).code == "bad_request"


@pytest.mark.parametrize("version", [2, "1", True, None])
def test_other_protocol_versions_are_unsupported(version: object) -> None:
    error = refuse(line(protocol=version, id=9, op="self_test"))
    assert (error.code, error.request_id) == ("unsupported_protocol", 9)


def test_oversized_request_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = line(protocol=1, id=7, op="self_test")
    monkeypatch.setattr(protocol, "MAX_MESSAGE_BYTES", len(raw))
    assert protocol.parse_request(raw).id == 7
    monkeypatch.setattr(protocol, "MAX_MESSAGE_BYTES", len(raw) - 1)
    assert refuse(raw).code == "bad_request"


def test_size_limit_is_64_mib() -> None:
    assert protocol.MAX_MESSAGE_BYTES == 64 * 1024 * 1024
