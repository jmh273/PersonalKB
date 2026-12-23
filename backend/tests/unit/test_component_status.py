"""元件狀態判定(design D7、D11、D12):每次讀磁碟,原因文案是字面值。"""

import shutil
from pathlib import Path

import pytest

from app.services.components import pins, status
from app.version import DATA_DIR_ENV
from tests.fakes.components import descriptor, install_fake

PIN = pins.ComponentPin(component_version=1, sha256="0123456789abcdef" * 4, zip_bytes=110_519_214)


@pytest.fixture(autouse=True)
def windows_with_pin(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(status, "PLATFORM", "win32")
    monkeypatch.setattr(pins, "OCR_PIN", PIN)


def _facts() -> tuple[str, int | None, str | None, str | None]:
    found = status.detect()
    return found.state, found.installed_version, found.action, found.reason


def test_not_installed() -> None:
    assert _facts() == ("not_installed", None, "install", None)


def test_not_installed_without_a_pin_says_not_offered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pins, "OCR_PIN", None)
    assert _facts() == ("not_installed", None, "install", "尚未提供下載")


def test_installed(tmp_path: Path) -> None:
    install_fake(tmp_path / "ocr")
    assert _facts() == ("installed", 1, None, None)


def test_manual_install_counts_even_without_a_pin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pins, "OCR_PIN", None)
    install_fake(tmp_path / "ocr")
    assert _facts() == ("installed", 1, None, None)


def test_deleting_the_folder_is_seen_at_once(tmp_path: Path) -> None:
    install_fake(tmp_path / "ocr")
    assert status.detect().state == "installed"
    shutil.rmtree(tmp_path / "ocr")
    assert status.detect().state == "not_installed"


def test_too_old(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pins, "MIN_COMPONENT_VERSION", 2)
    install_fake(tmp_path / "ocr")
    assert _facts() == ("incompatible", 1, "update", "這個版本的程式需要較新的元件,請按「更新」")


def test_newer_protocol_means_update_the_program(tmp_path: Path) -> None:
    install_fake(tmp_path / "ocr", version=2, protocol=2)
    assert _facts() == ("incompatible", 2, None, "元件比程式新,請先更新程式")


def test_newer_component_with_a_supported_protocol_is_fine(tmp_path: Path) -> None:
    install_fake(tmp_path / "ocr", version=9)
    assert _facts() == ("installed", 9, None, None)


@pytest.mark.parametrize(
    "content",
    [
        "\x00\x01 garbage {{",
        "[]",
        '{"name": "ocr"}',
        descriptor(name="something-else"),
        '{"name": "ocr", "component_version": "1", "protocol": 1, "engine": "x"}',
    ],
)
def test_unreadable_descriptor_is_broken(tmp_path: Path, content: str) -> None:
    install_fake(tmp_path / "ocr")
    (tmp_path / "ocr" / "component.json").write_text(content, encoding="utf-8")
    assert _facts() == ("broken", None, "install", "元件檔案不完整,請重新下載")


def test_folder_without_files_is_broken(tmp_path: Path) -> None:
    (tmp_path / "ocr").mkdir()
    assert _facts() == ("broken", None, "install", "元件檔案不完整,請重新下載")


def test_missing_executable_is_broken(tmp_path: Path) -> None:
    install_fake(tmp_path / "ocr")
    (tmp_path / "ocr" / "pkb-ocr.exe").unlink()
    assert status.detect().state == "broken"


def test_not_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "PLATFORM", "linux")
    install_fake(tmp_path / "ocr")
    assert _facts() == ("unsupported", None, "install", "只支援 Windows 版")
