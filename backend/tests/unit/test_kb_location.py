from pathlib import Path

import pytest

from app.config import settings
from app.services.library.kb_location import KbLocationError, is_inside, kb_root
from app.version import DATA_DIR_ENV


def test_unset_uses_knowledgebase_under_the_runtime_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(settings, "KB_DIR", "")
    assert kb_root() == tmp_path / "KnowledgeBase"


def test_absolute_path_is_used_as_is(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    target = tmp_path / "my kb"
    monkeypatch.setattr(settings, "KB_DIR", str(target))
    assert kb_root() == target


def test_relative_path_is_rejected_with_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "KB_DIR", "kb")
    with pytest.raises(KbLocationError) as info:
        kb_root()
    message = str(info.value)
    assert "完整路徑" in message
    assert "kb" in message


@pytest.mark.parametrize(
    ("path", "root", "expected"),
    [
        ("C:\\kb\\a", "C:\\kb", True),
        ("C:\\KB\\a", "C:\\kb", True),
        ("C:\\kb2", "C:\\kb", False),
        ("C:\\kb", "C:\\kb", True),
        ("C:\\other", "C:\\kb", False),
    ],
)
def test_is_inside(path: str, root: str, expected: bool) -> None:
    assert is_inside(path, root) is expected
