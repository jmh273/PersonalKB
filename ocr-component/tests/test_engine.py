"""引擎(design D3)。整個測試行程只載入一次模型;網路攔截是裝了就拿不掉的,放在子行程裡驗。"""

import socket
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from pkb_ocr import engine as engine_module
from pkb_ocr.engine import BadImageError, Box, Engine, MissingModelError, Page
from pkb_ocr.selftest import EXPECTED_LINES, SELFTEST_IMAGE

ROOT = Path(__file__).resolve().parents[1]
FAINT_IMAGE = ROOT / "tests" / "assets" / "faint.png"


@pytest.fixture(scope="session")
def engine() -> Engine:
    return engine_module.create_engine(threads=4)


def png(pixels: np.ndarray) -> bytes:
    ok, data = cv2.imencode(".png", pixels)
    assert ok
    return data.tobytes()


def sample_pixels() -> np.ndarray:
    pixels = cv2.imdecode(np.frombuffer(SELFTEST_IMAGE.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    assert pixels is not None
    return pixels


def texts(page: Page) -> list[str]:
    return [box.text.replace(" ", "") for box in page.boxes]


def bounds(box: Box) -> tuple[float, float, float, float]:
    xs = [x for x, _ in box.points]
    ys = [y for _, y in box.points]
    return min(xs), min(ys), max(xs), max(ys)


def test_reads_the_selftest_image(engine: Engine) -> None:
    page = engine.recognize(SELFTEST_IMAGE.read_bytes())
    assert (page.width, page.height) == (900, 260)
    assert texts(page) == ["辨識元件自我測試", "今天下午三點在圖書館開會"]
    assert list(EXPECTED_LINES) == texts(page)
    for box in page.boxes:
        left, top, right, bottom = bounds(box)
        assert len(box.points) == 4
        assert 0 <= left < right <= 900 and 0 <= top < bottom <= 260
        assert 0.5 < box.score <= 1


def test_blank_image_has_no_boxes(engine: Engine) -> None:
    page = engine.recognize(png(np.full((600, 800, 3), 255, np.uint8)))
    assert (page.width, page.height, page.boxes) == (800, 600, ())


def test_noisy_blank_paper_has_no_boxes(engine: Engine) -> None:
    noise = np.random.default_rng(1).normal(240, 6, (600, 800)).clip(0, 255).astype(np.uint8)
    assert engine.recognize(png(noise)).boxes == ()


def test_low_confidence_line_is_returned(engine: Engine) -> None:
    page = engine.recognize(FAINT_IMAGE.read_bytes())
    assert len(page.boxes) == 2
    assert page.boxes[1].score < 0.5


def test_coordinates_are_pixels_of_the_given_image(engine: Engine) -> None:
    """長邊超過引擎的 2000 上限時它會先縮小;回來的座標仍要是原圖的。"""
    canvas = np.full((2000, 3200, 3), 255, np.uint8)
    canvas[1500:1760, 2100:3000] = sample_pixels()
    page = engine.recognize(png(canvas))
    assert (page.width, page.height) == (3200, 2000)
    assert len(page.boxes) == 2
    for box in page.boxes:
        left, top, right, bottom = bounds(box)
        assert 2100 <= left < right <= 3000 and 1500 <= top < bottom <= 1760


def test_jpeg_is_accepted(engine: Engine) -> None:
    ok, data = cv2.imencode(".jpg", sample_pixels())
    assert ok
    assert texts(engine.recognize(data.tobytes())) == list(EXPECTED_LINES)


@pytest.mark.parametrize("data", [b"", b"this is not an image"])
def test_undecodable_bytes_are_a_bad_image(engine: Engine, data: bytes) -> None:
    with pytest.raises(BadImageError):
        engine.recognize(data)


def test_missing_model_is_named(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "PP-OCRv6_det_small.onnx").write_bytes(b"x")
    monkeypatch.setattr(engine_module, "MODEL_DIR", tmp_path)
    with pytest.raises(MissingModelError, match="PP-OCRv6_rec_small.onnx"):
        engine_module.create_engine(threads=1)


def run_python(code: str, *args: str) -> str:
    done = subprocess.run(
        [sys.executable, "-c", code, *args],
        cwd=ROOT,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return done.stdout.decode("ascii").strip().splitlines()[-1]


CONNECT = """
import socket, sys
from pkb_ocr import netguard
if sys.argv[2] == "guarded":
    netguard.install()
try:
    socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=5).close()
    print("connected", len(netguard.attempts))
except netguard.NetworkBlockedError:
    print("blocked", len(netguard.attempts))
"""


def test_netguard_blocks_connections_with_a_control() -> None:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = str(server.getsockname()[1])
        assert run_python(CONNECT, port, "open") == "connected 0"
        word, count = run_python(CONNECT, port, "guarded").split()
    assert word == "blocked" and int(count) >= 1


# 對照:拿掉 model_path、給空的模型資料夾,套件會想上網下載;攔截要看得到。
NO_MODEL_PATH = """
import sys
from pkb_ocr import netguard
netguard.install()
import numpy as np
from rapidocr import RapidOCR
try:
    RapidOCR(params={"Global.model_root_dir": sys.argv[1], "Global.log_level": "critical"})(
        np.zeros((64, 64, 3), np.uint8))
except Exception:
    pass
print("attempts", len(netguard.attempts))
"""

# 正式設定:同樣裝上攔截,建立引擎加辨識都不碰網路。
OUR_ENGINE = """
from pkb_ocr import netguard
netguard.install()
from pkb_ocr.engine import create_engine
from pkb_ocr.selftest import SELFTEST_IMAGE
page = create_engine(threads=4).recognize(SELFTEST_IMAGE.read_bytes())
print(len(page.boxes), len(netguard.attempts))
"""


def test_package_would_download_without_model_path(tmp_path: Path) -> None:
    word, count = run_python(NO_MODEL_PATH, str(tmp_path)).split()
    assert word == "attempts" and int(count) >= 1


def test_our_settings_never_touch_the_network() -> None:
    assert run_python(OUR_ENGINE) == "2 0"
