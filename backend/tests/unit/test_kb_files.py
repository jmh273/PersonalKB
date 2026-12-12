import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path

import pytest

from app.config import settings
from app.services.library import kb_files
from app.services.library.kb_files import (
    CategoryDirNotEmptyError,
    KbFileError,
    OutsideKnowledgeBaseError,
)
from app.version import DATA_DIR_ENV


@pytest.fixture
def kb(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    root = tmp_path / "kb"
    root.mkdir()
    monkeypatch.setattr(settings, "KB_DIR", str(root))
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path / "data"))
    return root


def _write_journal_by_hand(op_id: str, phase: str, pairs: list[tuple[Path, Path]], temps: list[Path]) -> Path:
    directory = kb_files.journal_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{op_id}.json"
    body = {
        "op_id": op_id,
        "phase": phase,
        "pairs": [[str(s), str(d)] for s, d in pairs],
        "temps": [str(t) for t in temps],
    }
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def _fail_on_call(number: int, error: OSError) -> tuple[Callable[[Path, Path], None], list[int]]:
    calls: list[int] = []

    def rename(src: Path, dst: Path) -> None:
        calls.append(1)
        if len(calls) == number:
            raise error
        os.rename(src, dst)

    return rename, calls


# --- 寫入只在知識庫內 ---


def test_copy_outside_the_knowledge_base_is_refused_and_nothing_appears(kb: Path, tmp_path: Path) -> None:
    src = tmp_path / "src.bin"
    src.write_bytes(b"x")
    outside = tmp_path / "elsewhere" / "x.pkb-tmp"
    with pytest.raises(OutsideKnowledgeBaseError):
        kb_files.copy_to_temp(src, outside)
    assert not outside.exists()
    assert not outside.parent.exists()


def test_sibling_directory_with_the_same_prefix_is_outside(kb: Path, tmp_path: Path) -> None:
    sibling = tmp_path / "kb2" / "a.pkb-tmp"
    src = tmp_path / "src.bin"
    src.write_bytes(b"x")
    with pytest.raises(OutsideKnowledgeBaseError):
        kb_files.copy_to_temp(src, sibling)
    assert not sibling.parent.exists()


def test_apply_renames_outside_is_refused_before_touching_anything(kb: Path, tmp_path: Path) -> None:
    inside = kb / "a.txt"
    inside.write_text("a", encoding="utf-8")
    with pytest.raises(OutsideKnowledgeBaseError):
        kb_files.apply_renames("op", [(inside, tmp_path / "out.txt")])
    assert inside.read_text(encoding="utf-8") == "a"
    assert not (tmp_path / "out.txt").exists()
    assert not kb_files.journal_dir().exists()


# --- 複製 ---


def test_copy_hash_size_and_mtime(kb: Path, tmp_path: Path) -> None:
    payload = bytes(range(256)) * 10_000 + b"tail"  # 2,560,004 位元組,跨 3 個 1 MiB 區塊
    src = tmp_path / "src.bin"
    src.write_bytes(payload)
    wanted_ns = 1_700_000_000_123_456_700
    os.utime(src, ns=(wanted_ns, wanted_ns))
    before = src.stat().st_mtime_ns
    dst = kb / "會議" / "週會.audio.mp3.pkb-tmp"
    result = kb_files.copy_to_temp(src, dst)
    assert dst.read_bytes() == payload
    assert result.sha256 == hashlib.sha256(payload).hexdigest()
    assert result.size == 2_560_004
    assert dst.stat().st_mtime_ns == wanted_ns
    assert src.stat().st_mtime_ns == before


# --- 批次改名 ---


def test_existing_destination_is_refused_and_both_files_stay(kb: Path) -> None:
    a, b = kb / "a.txt", kb / "b.txt"
    a.write_text("A", encoding="utf-8")
    b.write_text("B", encoding="utf-8")
    with pytest.raises(KbFileError, match="b.txt"):
        kb_files.apply_renames("op", [(a, b)])
    assert a.read_text(encoding="utf-8") == "A"
    assert b.read_text(encoding="utf-8") == "B"


def test_second_rename_failing_restores_the_first_and_removes_the_journal(kb: Path) -> None:
    names = ["一.audio.mp3", "二.polished.srt", "三.polished.txt"]
    pairs = []
    for name in names:
        (kb / name).write_text(name, encoding="utf-8")
        pairs.append((kb / name, kb / "新" / name))
    (kb / "新").mkdir()
    rename, _calls = _fail_on_call(2, OSError(5, "boom"))
    with pytest.raises(KbFileError) as info:
        kb_files.apply_renames("op", pairs, rename_fn=rename)
    assert "二.polished.srt" in str(info.value)
    for name in names:
        assert (kb / name).read_text(encoding="utf-8") == name
        assert not (kb / "新" / name).exists()
    assert list(kb_files.journal_dir().glob("*.json")) == []


def test_sharing_violation_is_retried_then_succeeds(kb: Path) -> None:
    a = kb / "a.txt"
    a.write_text("A", encoding="utf-8")
    attempts: list[int] = []
    sleeps: list[float] = []

    def rename(src: Path, dst: Path) -> None:
        attempts.append(1)
        if len(attempts) <= 2:
            raise PermissionError(13, "in use", None, 32)
        os.rename(src, dst)

    kb_files.apply_renames("op", [(a, kb / "b.txt")], rename_fn=rename, sleep_fn=sleeps.append)
    assert (kb / "b.txt").read_text(encoding="utf-8") == "A"
    assert len(sleeps) == 2
    assert len(attempts) == 3


def test_other_permission_errors_are_not_retried(kb: Path) -> None:
    a = kb / "a.txt"
    a.write_text("A", encoding="utf-8")
    sleeps: list[float] = []
    rename, calls = _fail_on_call(1, PermissionError(13, "denied", None, 1314))
    with pytest.raises(KbFileError):
        kb_files.apply_renames("op", [(a, kb / "b.txt")], rename_fn=rename, sleep_fn=sleeps.append)
    assert sleeps == []
    assert len(calls) == 1


def test_commit_then_finish_removes_backup_files_and_journal(kb: Path) -> None:
    name = kb / "x.polished.txt"
    name.write_text("old", encoding="utf-8")
    temp = kb / "x.polished.txt.pkb-tmp"
    temp.write_text("new", encoding="utf-8")
    bak = kb / "x.polished.txt.pkb-bak"
    kb_files.apply_renames("op", [(name, bak), (temp, name)], temps=[temp])
    assert name.read_text(encoding="utf-8") == "new"
    kb_files.mark_committed("op")
    assert kb_files.finish("op") == []
    assert not bak.exists()
    assert name.read_text(encoding="utf-8") == "new"
    assert list(kb_files.journal_dir().glob("*.json")) == []


def test_undo_after_a_failed_database_commit_restores_the_old_files(kb: Path) -> None:
    name = kb / "x.polished.txt"
    name.write_text("old", encoding="utf-8")
    temp = kb / "x.polished.txt.pkb-tmp"
    temp.write_text("new", encoding="utf-8")
    bak = kb / "x.polished.txt.pkb-bak"
    kb_files.apply_renames("op", [(name, bak), (temp, name)], temps=[temp])
    assert kb_files.undo("op") == []
    assert name.read_text(encoding="utf-8") == "old"
    assert not bak.exists() and not temp.exists()
    assert list(kb_files.journal_dir().glob("*.json")) == []


# --- 啟動回復 ---


def test_recover_rolls_back_a_renaming_journal(kb: Path) -> None:
    old_a, old_b = kb / "A" / "週會.audio.mp3", kb / "A" / "週會.polished.txt"
    new_a, new_b = kb / "B" / "週會.audio.mp3", kb / "B" / "週會.polished.txt"
    (kb / "A").mkdir()
    (kb / "B").mkdir()
    old_a.write_text("mp3", encoding="utf-8")
    old_b.write_text("txt", encoding="utf-8")
    os.rename(old_a, new_a)  # 作業已搬了第一個檔就結束
    journal = _write_journal_by_hand("op", "renaming", [(old_a, new_a), (old_b, new_b)], [])
    assert kb_files.recover() == []
    assert old_a.read_text(encoding="utf-8") == "mp3"
    assert old_b.read_text(encoding="utf-8") == "txt"
    assert not new_a.exists()
    assert not journal.exists()


def test_recover_cleans_leftovers_of_a_committed_journal(kb: Path) -> None:
    name = kb / "x.polished.txt"
    bak = kb / "x.polished.txt.pkb-bak"
    name.write_text("new", encoding="utf-8")
    bak.write_text("old", encoding="utf-8")
    journal = _write_journal_by_hand(
        "op", "committed", [(name, bak), (kb / "x.polished.txt.pkb-tmp", name)], []
    )
    assert kb_files.recover() == []
    assert not bak.exists()
    assert name.read_text(encoding="utf-8") == "new"
    assert not journal.exists()


def test_recover_keeps_and_reports_an_unreadable_journal(kb: Path) -> None:
    directory = kb_files.journal_dir()
    directory.mkdir(parents=True)
    bad = directory / "broken.json"
    bad.write_text("{not json", encoding="utf-8")
    problems = kb_files.recover()
    assert len(problems) == 1
    assert "broken.json" in problems[0]
    assert bad.exists()


def test_recover_without_a_journal_directory_does_nothing(kb: Path) -> None:
    assert kb_files.recover() == []


# --- 分類資料夾 ---


def test_create_category_dir_reuses_an_existing_folder(kb: Path) -> None:
    (kb / "講座").mkdir()
    (kb / "講座" / "keep.txt").write_text("k", encoding="utf-8")
    assert kb_files.create_category_dir("講座") is False
    assert (kb / "講座" / "keep.txt").read_text(encoding="utf-8") == "k"
    assert kb_files.create_category_dir("新") is True
    assert (kb / "新").is_dir()


def test_remove_category_dir_lists_at_most_five_names(kb: Path) -> None:
    (kb / "滿").mkdir()
    for index in range(7):
        (kb / "滿" / f"f{index}.txt").write_text("x", encoding="utf-8")
    with pytest.raises(CategoryDirNotEmptyError) as info:
        kb_files.remove_category_dir("滿")
    assert info.value.names == ["f0.txt", "f1.txt", "f2.txt", "f3.txt", "f4.txt"]
    assert (kb / "滿" / "f6.txt").exists()


def test_remove_empty_category_dir_and_rename_case_only(kb: Path) -> None:
    (kb / "Work").mkdir()
    kb_files.rename_category_dir("Work", "work")
    assert [p.name for p in kb.iterdir()] == ["work"]
    kb_files.remove_category_dir("work")
    assert list(kb.iterdir()) == []


# --- 單檔原子寫入與刪除(knowledge-graph 3.1) ---


def test_write_file_atomic_writes_the_exact_bytes_and_leaves_no_temp(kb: Path) -> None:
    (kb / "中醫").mkdir()
    target = kb / "中醫" / ".pkb-graph.json"
    data = b"\xef\xbb\xbf{\"a\": 1}\r\n\x00\xff"
    kb_files.write_file_atomic(target, data)
    assert target.read_bytes() == data
    assert sorted(p.name for p in (kb / "中醫").iterdir()) == [".pkb-graph.json"]


def test_write_file_atomic_replaces_an_existing_file_entirely(kb: Path) -> None:
    (kb / "中醫").mkdir()
    target = kb / "中醫" / ".pkb-graph.json"
    target.write_bytes(b"old old old old old")
    kb_files.write_file_atomic(target, b"new")
    assert target.read_bytes() == b"new"


def test_write_file_atomic_failure_keeps_the_old_file_and_removes_the_temp(
    kb: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (kb / "中醫").mkdir()
    target = kb / "中醫" / ".pkb-graph.json"
    target.write_bytes(b"old")

    def boom(src: object, dst: object) -> None:
        raise OSError(5, "注入的失敗")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(KbFileError):
        kb_files.write_file_atomic(target, b"new")
    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in (kb / "中醫").iterdir()) == [".pkb-graph.json"]


def test_write_file_atomic_outside_the_knowledge_base_is_refused(kb: Path, tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere" / "x.json"
    outside.parent.mkdir()
    with pytest.raises(OutsideKnowledgeBaseError):
        kb_files.write_file_atomic(outside, b"x")
    assert list(outside.parent.iterdir()) == []


def test_remove_file_removes_ignores_missing_and_refuses_outside(kb: Path, tmp_path: Path) -> None:
    (kb / "中醫").mkdir()
    target = kb / "中醫" / ".pkb-graph.json"
    target.write_bytes(b"x")
    kb_files.remove_file(target)
    assert not target.exists()
    kb_files.remove_file(target)  # 不存在不算錯
    outside = tmp_path / "keep.json"
    outside.write_bytes(b"keep")
    with pytest.raises(OutsideKnowledgeBaseError):
        kb_files.remove_file(outside)
    assert outside.read_bytes() == b"keep"
