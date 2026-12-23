"""子行程生命週期(design D4、D6):對假元件跑,涵蓋 D14 列的每一種壞行為。"""

import json
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from app.services.ocr import protocol, worker
from app.services.ocr.protocol import OcrFailedError
from tests.fakes.processes import logged_pids, pid_alive, wait_gone

FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_component.py"

MakeWorker = Callable[..., worker.Worker]


@pytest.fixture
def make(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[MakeWorker]:
    """造 worker;每例結束後斷言沒有殘留子行程(看假元件自己記下的 PID)。"""
    monkeypatch.setattr(worker, "READY_TIMEOUT_S", 10.0)
    monkeypatch.setattr(worker, "PAGE_TIMEOUT_S", 10.0)
    monkeypatch.setattr(worker, "SELF_TEST_TIMEOUT_S", 10.0)
    monkeypatch.setattr(worker, "CLOSE_TIMEOUT_S", 5.0)
    log = tmp_path / "pids.log"
    made: list[worker.Worker] = []

    def build(behavior: str, *extra: str) -> worker.Worker:
        command = [sys.executable, str(FAKE), behavior, "--log", str(log), *extra]
        made.append(worker.Worker(command, cwd=tmp_path))
        return made[-1]

    yield build
    closed_by_test = [w for w in made if w.alive]
    for one in closed_by_test:
        one.close()
    leftover = wait_gone(logged_pids(str(log)))
    assert leftover == [], f"殘留子行程:{leftover}"


def test_recognize_round_trip_keeps_chinese_and_engine(make: MakeWorker, tmp_path: Path) -> None:
    one = make("ok")
    one.start()
    page = one.recognize(b"abc")
    assert (page.width, page.height) == (100, 50)
    assert [box.text for box in page.boxes] == ["中文 YWJj"]
    assert page.boxes[0].score == 0.5
    assert page.boxes[0].points == ((0.0, 0.0), (10.0, 0.0), (10.0, 5.0), (0.0, 5.0))
    info = json.loads(page.engine)
    assert Path(info["cwd"]) == tmp_path
    one.self_test()


def test_child_environment_is_reset_for_a_frozen_parent(
    make: MakeWorker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "C:\\parent\\_internal")
    monkeypatch.setenv("_MEIPASS2", "C:\\parent\\_internal")
    one = make("ok")
    one.start()
    env = json.loads(one.recognize(b"a").engine)["env"]
    assert env == {"PYINSTALLER_RESET_ENVIRONMENT": "1"}


def test_child_is_started_without_a_console_window(
    make: MakeWorker, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[int] = []
    real = subprocess.Popen

    def spy(*args: object, **kwargs: object) -> object:
        seen.append(int(str(kwargs.get("creationflags", 0))))
        return real(*args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(subprocess, "Popen", spy)
    make("ok").start()
    assert seen == [0x08000000 if sys.platform == "win32" else 0]


def _fails(action: Callable[[], object]) -> str:
    with pytest.raises(OcrFailedError) as caught:
        action()
    return caught.value.code


def test_never_ready_times_out_and_is_killed(make: MakeWorker, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "READY_TIMEOUT_S", 1.0)
    one = make("never_ready")
    assert _fails(one.start) == "timeout"
    assert not one.alive


def test_exit_at_start_is_start_failed(make: MakeWorker) -> None:
    one = make("exit_at_start")
    assert _fails(one.start) == "start_failed"
    assert not one.alive


def test_missing_executable_is_start_failed(tmp_path: Path) -> None:
    one = worker.Worker([str(tmp_path / "no-such.exe")], cwd=tmp_path)
    assert _fails(one.start) == "start_failed"


@pytest.mark.parametrize(
    ("behavior", "code"),
    [("crash", "crashed"), ("not_json", "bad_reply"), ("wrong_id", "bad_reply"), ("wrong_shape", "bad_reply")],
)
def test_broken_replies_discard_the_child(make: MakeWorker, behavior: str, code: str) -> None:
    one = make(behavior)
    one.start()
    assert _fails(lambda: one.recognize(b"a")) == code
    assert not one.alive


def test_hang_times_out_and_is_killed(make: MakeWorker, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "PAGE_TIMEOUT_S", 1.0)
    one = make("hang")
    one.start()
    assert _fails(lambda: one.recognize(b"a")) == "timeout"
    assert not one.alive


def test_child_that_stops_reading_times_out_even_with_a_large_image(
    make: MakeWorker, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 管道塞滿時寫入本身就會卡住:逾時必須連寫入一起算。
    monkeypatch.setattr(worker, "PAGE_TIMEOUT_S", 1.0)
    one = make("not_reading")
    one.start()
    assert _fails(lambda: one.recognize(b"a" * (4 * 1024 * 1024))) == "timeout"
    assert not one.alive


def test_wrong_protocol_version_is_rejected_at_start(make: MakeWorker) -> None:
    one = make("wrong_protocol")
    assert _fails(one.start) == "bad_reply"
    assert not one.alive


def test_lots_of_stderr_does_not_block_and_only_the_tail_is_kept(make: MakeWorker) -> None:
    one = make("noisy_stderr")
    one.start()
    assert one.recognize(b"a").width == 100
    assert one.recognize(b"a").width == 100
    one.close()
    tail = one.stderr_tail()
    assert len(tail) <= 4096
    assert tail.rstrip().endswith("last-stderr-line")


@pytest.mark.parametrize(("behavior", "code"), [("bad_image", "bad_image"), ("internal_error", "internal")])
def test_error_replies_keep_the_child(make: MakeWorker, behavior: str, code: str) -> None:
    one = make(behavior)
    one.start()
    assert _fails(lambda: one.recognize(b"a")) == code
    assert one.alive


def test_failed_self_test_is_reported(make: MakeWorker) -> None:
    one = make("fail_self_test")
    one.start()
    assert _fails(one.self_test) == "internal"


def test_oversized_image_is_refused_without_sending(
    make: MakeWorker, monkeypatch: pytest.MonkeyPatch
) -> None:
    one = make("ok")
    one.start()
    monkeypatch.setattr(protocol, "MAX_MESSAGE_BYTES", 100)  # 啟動後才縮:讀取端的行長上限也用它
    assert _fails(lambda: one.recognize(b"a" * 200)) == "bad_image"
    assert one.alive


def test_close_lets_the_child_exit_on_stdin_eof(make: MakeWorker) -> None:
    one = make("ok")
    one.start()
    pid = json.loads(one.recognize(b"a").engine)["pid"]
    one.close()
    assert one.returncode == 0
    assert not pid_alive(pid)


def test_close_kills_a_child_that_ignores_eof(make: MakeWorker, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "CLOSE_TIMEOUT_S", 0.5)
    one = make("ignore_eof")
    one.start()
    pid = json.loads(one.recognize(b"a").engine)["pid"]
    one.close()
    assert not one.alive
    assert wait_gone([pid]) == []
