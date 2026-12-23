"""發版守門 `tools/check_component_pin.py`(design D8):空值與假值各紅在自己的代碼。"""

import subprocess
import sys
from pathlib import Path

import pytest

from app.services.components import pins
from tools import check_component_pin

BACKEND = Path(__file__).resolve().parents[2]
SCRIPT = BACKEND / "tools" / "check_component_pin.py"
GOOD_SHA = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
OFFICIAL = "https://github.com/jmh273/PersonalKB/releases/download"


def _run(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    pin: pins.ComponentPin | None,
    base: str = OFFICIAL,
) -> tuple[int, list[str]]:
    monkeypatch.setattr(pins, "OCR_PIN", pin)
    monkeypatch.setattr(pins, "DOWNLOAD_BASE", base)
    code = check_component_pin.main(pins)
    out = capsys.readouterr().out
    return code, [line.split()[0] for line in out.splitlines() if line.startswith("[")]


def _pin(version: int = 1, sha: str = GOOD_SHA, size: int = 110_519_214) -> pins.ComponentPin:
    return pins.ComponentPin(version, sha, size)


def test_a_well_shaped_pin_passes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(monkeypatch, capsys, _pin()) == (0, [])


@pytest.mark.parametrize(
    ("pin", "base", "tag"),
    [
        (None, OFFICIAL, "[PIN-EMPTY]"),
        (_pin(sha="0" * 64), OFFICIAL, "[PIN-SHA]"),
        (_pin(sha="a" * 64), OFFICIAL, "[PIN-SHA]"),
        (_pin(sha=GOOD_SHA.upper()), OFFICIAL, "[PIN-SHA]"),
        (_pin(sha=GOOD_SHA[:63]), OFFICIAL, "[PIN-SHA]"),
        (_pin(sha=GOOD_SHA + "\n"), OFFICIAL, "[PIN-SHA]"),
        (_pin(), "http://127.0.0.1:8000/dl", "[PIN-URL]"),
        (_pin(size=0), OFFICIAL, "[PIN-SIZE]"),
        (_pin(size=700 * 1048576), OFFICIAL, "[PIN-SIZE]"),
        (_pin(version=0), OFFICIAL, "[PIN-VERSION]"),
    ],
)
def test_each_bad_value_fails_with_its_own_tag(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    pin: pins.ComponentPin | None,
    base: str,
    tag: str,
) -> None:
    assert _run(monkeypatch, capsys, pin, base) == (1, [tag])


def test_all_problems_are_listed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code, tags = _run(monkeypatch, capsys, _pin(0, "bad", 0), "http://127.0.0.1/dl")
    assert (code, tags) == (1, ["[PIN-URL]", "[PIN-VERSION]", "[PIN-SHA]", "[PIN-SIZE]"])


def test_running_the_script_matches_the_committed_pin() -> None:
    """照正式的 `pins.OCR_PIN` 判斷:空著時擋下,填了值要放行(填值那一次不必改本條)。

    `-I -S`:不帶環境與 site-packages,證明它只靠標準函式庫(CI 的 version job 沒有裝相依)。
    """
    result = subprocess.run(
        [sys.executable, "-I", "-S", str(SCRIPT)], capture_output=True, cwd=BACKEND.parent
    )
    output = result.stdout.decode("ascii")
    if pins.OCR_PIN is None:
        assert result.returncode == 1, output
        assert output.startswith("[PIN-EMPTY]"), output
    else:
        assert result.returncode == 0, output
        assert "[PIN-" not in output, output
