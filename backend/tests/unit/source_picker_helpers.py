"""選擇視窗測試共用的假對話框:不碰 Win32。"""

import threading

import pytest

from app.services.source_picker import dialog

FAKE_LIMIT = 5.0  # 假對話框最多停這麼久:守門壞掉時是紅燈,不是卡住


class FakeDialog:
    """`run` 停在對話框執行緒上,直到測試呼叫 `choose`,或收到第 `dismissals_needed` 次 `dismiss`。"""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, dismissals_needed: int = 1) -> None:
        self.dismissals_needed = dismissals_needed
        self.ignore_dismiss = False
        self.specs: list[dialog.DialogSpec] = []
        self.dismissed = 0
        self.fronted = 0
        self.front_after = 1
        self.timed_out = False
        self.opened = threading.Event()
        self.finish = threading.Event()
        self.result: list[str] | None = None
        self.error: BaseException | None = None
        monkeypatch.setattr(dialog, "run", self.run)
        monkeypatch.setattr(dialog, "dismiss", self.dismiss)
        monkeypatch.setattr(dialog, "bring_to_front", self.bring_to_front)

    def run(self, spec: dialog.DialogSpec) -> list[str] | None:
        self.specs.append(spec)
        self.opened.set()
        if not self.finish.wait(FAKE_LIMIT):
            self.timed_out = True
        self.finish.clear()
        if self.error is not None:
            raise self.error
        return self.result

    def dismiss(self, thread_id: int) -> None:
        self.dismissed += 1
        if not self.ignore_dismiss and self.dismissed >= self.dismissals_needed:
            self.finish.set()

    def bring_to_front(self, thread_id: int) -> bool:
        self.fronted += 1
        return self.fronted >= self.front_after

    def choose(self, paths: list[str] | None) -> None:
        self.result = paths
        self.finish.set()
