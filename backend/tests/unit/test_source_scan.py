import os
from datetime import datetime
from pathlib import Path

import pytest

from app.services.library.source_scan import (
    GroupInfo,
    SourceError,
    compare,
    find_preselect,
    hash_file,
    normalize_inputs,
    scan_folder,
)
from tests.unit.vt_fixture import aligned_cues, make_group, srt_bytes, txt_bytes


@pytest.fixture
def kb(tmp_path: Path) -> Path:
    return tmp_path / "kb"


def _by_prefix(groups: list[GroupInfo]) -> dict[str, GroupInfo]:
    return {g.prefix: g for g in groups}


def test_only_the_polished_versions_join_the_group(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "週會", cues=aligned_cues(("甲", "乙")))
    (src / "週會.srt").write_bytes(b"raw srt")
    (src / "週會.txt").write_bytes(b"raw txt")
    (src / "週會.transcript.raw.json").write_text("{}", encoding="utf-8")
    groups = scan_folder(src, kb)
    assert [g.prefix for g in groups] == ["週會"]
    assert sorted(p.name for p in groups[0].files.values()) == [
        "週會.audio.mp3",
        "週會.polished.srt",
        "週會.polished.txt",
    ]
    assert groups[0].reason is None


def test_extended_prefix_belongs_to_the_other_group(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    (src).mkdir()
    (src / "X.audio.mp3").write_bytes(b"a")
    (src / "X.polished.audio.mp3").write_bytes(b"b")
    (src / "X.polished.txt").write_bytes(txt_bytes(["甲"]))
    groups = _by_prefix(scan_folder(src, kb))
    assert sorted(p.name for p in groups["X"].files.values()) == ["X.audio.mp3"]
    assert groups["X"].reason == "沒有潤稿 TXT"
    assert "polished_txt" not in groups["X.polished"].files


def test_only_txt_is_not_importable_no_mp3(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "筆記.polished.txt").write_bytes(txt_bytes(["甲"]))
    group = scan_folder(src, kb)[0]
    assert group.reason == "沒有 MP3"


def test_mp3_without_txt_reason(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.audio.mp3").write_bytes(b"a")
    (src / "a.polished.srt").write_bytes(srt_bytes([(0, 1000, "甲")]))
    assert scan_folder(src, kb)[0].reason == "沒有潤稿 TXT"


def test_part_file_means_voicetranscribe_is_still_working(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "c")
    (src / "c.audio.mp3.part").write_bytes(b"x")
    assert scan_folder(src, kb)[0].reason == "VoiceTranscribe 還在處理"


def test_undecodable_txt_reason(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "d")
    (src / "d.polished.txt").write_bytes(b"\x81\x20\xfe")
    assert scan_folder(src, kb)[0].reason == "潤稿 TXT 的文字編碼無法辨識"


def test_timed_and_untimed(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "a", lines=("甲", "乙"), cues=aligned_cues(("甲", "乙")))
    make_group(src, "b", lines=("甲", "乙"), cues=aligned_cues(("甲", "丙")))
    make_group(src, "c", lines=("甲", "乙"))
    groups = _by_prefix(scan_folder(src, kb))
    assert (groups["a"].timed, groups["b"].timed, groups["c"].timed) == (True, False, False)
    assert groups["a"].has_srt and groups["b"].has_srt and not groups["c"].has_srt


def test_quoted_path_and_file_path_preselect(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "錄音 會議"
    make_group(src, "週會")
    make_group(src, "月會")
    quoted = normalize_inputs([f'  "{src}"  '])
    assert quoted.folder == src and quoted.filenames == []
    picked = normalize_inputs([str(src / "週會.polished.txt")])
    assert picked.folder == src and picked.filenames == ["週會.polished.txt"]
    groups = scan_folder(picked.folder, kb)
    assert find_preselect(groups, picked.filenames) == ["週會"]
    assert find_preselect(groups, []) == []
    assert find_preselect(groups, ["不相干.txt"]) == []


def test_missing_path_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SourceError, match="找不到"):
        normalize_inputs([str(tmp_path / "nope")])


def test_source_inside_or_containing_the_knowledge_base_is_rejected(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    (kb / "會議").mkdir(parents=True)
    with pytest.raises(SourceError, match="知識庫本身"):
        scan_folder(kb / "會議", kb)
    with pytest.raises(SourceError, match="包含知識庫"):
        scan_folder(tmp_path, kb)


def test_recorded_at_from_manifest(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "a", manifest={"started_at": "2026-11-30T14:05:09", "total_duration_s": 1234.5})
    group = scan_folder(src, kb)[0]
    assert group.recorded_at == datetime(2026, 11, 30, 14, 5, 9)
    assert group.recorded_at_source == "manifest"


def test_recorded_at_falls_back_to_mp3_mtime(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    paths = make_group(src, "a")
    wanted = datetime(2026, 5, 6, 7, 8, 9)
    stamp = wanted.timestamp()
    os.utime(paths["audio"], (stamp, stamp))
    group = scan_folder(src, kb)[0]
    assert group.recorded_at == wanted
    assert group.recorded_at_source == "mtime"


def test_invalid_started_at_falls_back_to_mtime(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "a", manifest={"started_at": "昨天"})
    assert scan_folder(src, kb)[0].recorded_at_source == "mtime"


def test_duration_falls_back_manifest_then_srt_then_none(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "m", manifest={"total_duration_s": 1234.5})
    make_group(src, "s", lines=("甲",), cues=[(0, (42 * 60 + 10) * 1000 + 500, "甲")])
    make_group(src, "n")
    groups = _by_prefix(scan_folder(src, kb))
    assert groups["m"].duration_s == 1234.5
    assert groups["s"].duration_s == 2530.5
    assert groups["n"].duration_s is None


def test_compare_same_then_one_char_changed_then_extra_srt(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    paths = make_group(src, "a", lines=("你好", "世界"))
    stored = {
        "audio": hash_file(paths["audio"]),
        "polished_txt": hash_file(paths["polished_txt"]),
    }
    assert compare(stored, src, "a") is True
    # 把「你好」改成「你壞」:UTF-8 都是 3 位元組,檔案大小不變,只有雜湊不同
    original = paths["polished_txt"].read_bytes()
    changed = original.replace("好".encode(), "壞".encode())
    assert len(changed) == len(original) and changed != original
    paths["polished_txt"].write_bytes(changed)
    assert compare(stored, src, "a") is False
    paths["polished_txt"].write_bytes(original)
    assert compare(stored, src, "a") is True
    (src / "a.polished.srt").write_bytes(srt_bytes([(0, 1000, "你好")]))
    assert compare(stored, src, "a") is False


def test_hash_file_matches_known_sha256(tmp_path: Path) -> None:
    path = tmp_path / "x"
    path.write_bytes(b"abc")
    # SHA-256("abc") 的公開測試向量
    assert hash_file(path) == (
        3,
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    )



def test_document_files_in_the_source_folder_belong_to_no_recording_group(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "報告.txt").write_bytes(txt_bytes(["甲"]))
    (src / "講義.pdf").write_bytes(b"%PDF-fixture")
    assert scan_folder(src, kb) == []


def test_several_files_of_one_group_preselect_it_once(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "週會", cues=aligned_cues(("甲",)))
    make_group(src, "月會")
    make_group(src, "訪談")
    names = ["週會.audio.mp3", "週會.polished.srt", "週會.polished.txt"]
    picked = normalize_inputs([str(src / name) for name in names])
    assert (picked.folder, picked.filenames) == (src, names)
    assert find_preselect(scan_folder(src, kb), picked.filenames) == ["週會"]


def test_files_of_two_groups_preselect_both_in_the_given_order(tmp_path: Path, kb: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "a")
    make_group(src, "b")
    groups = scan_folder(src, kb)
    assert find_preselect(groups, ["b.polished.txt", "不相干.txt", "a.audio.mp3"]) == ["b", "a"]


def test_parent_folders_are_compared_resolved_and_without_case(tmp_path: Path) -> None:
    src = tmp_path / "Src"
    src.mkdir()
    (src / "a.pdf").write_bytes(b"x")
    (src / "b.pdf").write_bytes(b"y")
    second = str(tmp_path / "Src" / "." / "b.pdf")
    if os.path.isdir(tmp_path / "SRC"):  # 不分大小寫的檔案系統
        second = str(tmp_path / "SRC" / "b.pdf")
    assert normalize_inputs([str(src / "a.pdf"), second]).filenames == ["a.pdf", "b.pdf"]


def test_a_selection_that_cannot_be_used_is_rejected(tmp_path: Path) -> None:
    for folder in ("甲", "乙"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.pdf").write_bytes(b"x")
    first, second = str(tmp_path / "甲" / "a.pdf"), str(tmp_path / "乙" / "a.pdf")
    cases = [
        ([], "請填入來源資料夾或檔案的路徑"),
        ([""], "請填入來源資料夾或檔案的路徑"),
        ([first, '  ""  '], "請填入來源資料夾或檔案的路徑"),
        ([first, second], "一次只能選同一個資料夾裡的檔案"),
        ([str(tmp_path / "甲"), first], "一次只能選一個資料夾"),
        ([str(tmp_path / "甲"), str(tmp_path / "乙")], "一次只能選一個資料夾"),
        ([first, str(tmp_path / "甲" / "gone.pdf")], "找不到路徑:"),
    ]
    for paths, reason in cases:
        with pytest.raises(SourceError) as info:
            normalize_inputs(paths)
        assert str(info.value).startswith(reason), paths

