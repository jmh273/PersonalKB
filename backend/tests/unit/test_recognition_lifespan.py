"""啟動續做、`rendering` 回復、規則重判、結束(pdf-ocr D7):真的子行程跑 `serve()`。

一律隨機埠、丟棄式資料目錄、假的 OCR 元件;只結束自己啟動的行程。
"""

import signal
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from app.services.index import doc_segmenter
from tests.fakes.processes import logged_pids, wait_gone
from tests.unit.test_second_start import BACKEND, App

HELPER = BACKEND / "tests" / "fakes" / "serve_with_fake_ocr.py"


class FakeOcrApp(App):
    behavior = "ok"

    def env(self) -> dict[str, str]:
        return {**super().env(), "PKB_KB_DIR": str(self.data / "kb")}

    def component_log(self) -> Path:
        return self.logs / "component.pids"

    def seed(self) -> None:
        subprocess.run([sys.executable, str(HELPER), "seed"], cwd=BACKEND, env=self.env(), check=True, timeout=60)

    def start(self) -> subprocess.Popen[bytes]:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        with open(self.logs / f"run{len(self.started) + 1}.log", "wb") as out:
            process = subprocess.Popen(
                [sys.executable, str(HELPER), "serve", self.behavior, str(self.component_log())],
                cwd=BACKEND,
                env=self.env(),
                stdout=out,
                stderr=subprocess.STDOUT,
                creationflags=flags,
            )
        self.started.append(process)
        return process

    def query(self, sql: str) -> list[tuple[object, ...]]:
        connection = sqlite3.connect(self.data / "personalkb.db", timeout=10)
        try:
            rows = connection.execute(sql).fetchall()
            connection.commit()
            return rows
        finally:
            connection.close()

    def statuses(self) -> list[object]:
        return [row[0] for row in self.query("SELECT status FROM doc_pages ORDER BY item_id, page")]


@pytest.fixture
def app(tmp_path: Path) -> Iterator[FakeOcrApp]:
    data, logs = tmp_path / "data", tmp_path / "logs"
    data.mkdir()
    logs.mkdir()
    built = FakeOcrApp(data, logs)
    yield built
    built.stop_all()


def _until(predicate: Callable[[], bool], app: FakeOcrApp, seconds: float = 30) -> None:
    deadline = time.monotonic() + seconds
    while not predicate():
        assert time.monotonic() < deadline, app.log().read_text(errors="replace")
        time.sleep(0.1)


def test_startup_marks_the_crashed_page_resumes_the_rest_and_replans(app: FakeOcrApp) -> None:
    app.seed()
    app.wait_ready(app.start())
    _until(lambda: app.statuses() == ["failed", "done", "done"], app)
    assert app.query("SELECT error_message FROM doc_pages WHERE status = 'failed'") == [("上次處理這一頁時程式異常結束",)]
    _until(lambda: app.query("SELECT plan_rule FROM pdf_documents") == [(doc_segmenter.PDF_SEGMENTER,)] * 2, app)


def test_a_stop_signal_during_recognition_ends_the_process_quickly(app: FakeOcrApp) -> None:
    app.behavior = "hang"  # 元件收到圖就不回:沒有結束子行程的話要等它自己 30 秒後結束
    app.seed()
    process = app.start()
    app.wait_ready(process)
    _until(lambda: len(logged_pids(str(app.component_log()))) == 1, app)
    time.sleep(0.5)  # 讓這一頁的圖送到元件
    began = time.monotonic()
    process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT)
    process.wait(timeout=20)
    assert time.monotonic() - began < 8, app.log().read_text(errors="replace")
    assert wait_gone(logged_pids(str(app.component_log()))) == []
    assert app.statuses() == ["failed", "pending", "pending"]  # 正常結束不算這一頁失敗


def test_a_second_start_does_not_mark_the_page_being_rendered(app: FakeOcrApp) -> None:
    app.behavior = "hang"
    app.seed()
    first = app.start()
    app.wait_ready(first)
    # 等圖送到元件:在那之前第一份可能還在算繪第 2 頁,它放回 `pending` 會蓋掉下面寫的值
    _until(lambda: len(logged_pids(str(app.component_log()))) == 1, app)
    app.query("UPDATE doc_pages SET status = 'rendering' WHERE page = 2")  # 第一份正在算繪的樣子
    second = app.start()
    assert second.wait(timeout=60) == 3, app.log().read_text(errors="replace")
    assert app.statuses()[1] == "rendering"
