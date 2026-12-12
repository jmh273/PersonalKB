"""kg split 規則的測試(自造小樣本,不讀 KnowledgeBase)。"""

from pathlib import Path

import pytest

from tools.kg.__main__ import main
from tools.kg.split_rule import normalize_newlines, split_text


def test_split_limit_cuts_between_lines() -> None:
    # 三行各 4 字(含換行),上限 10:第 3 行放不進第 1 段
    segs = split_text("aaa\nbbb\nccc\n", 10)
    assert [s.text for s in segs] == ["aaa\nbbb\n", "ccc\n"]
    assert [(s.line_from, s.line_to) for s in segs] == [(1, 2), (3, 3)]


def test_long_single_line_is_own_segment_not_truncated() -> None:
    long_line = "x" * 15 + "\n"
    segs = split_text("ab\n" + long_line + "cd\n", 10)
    assert [s.text for s in segs] == ["ab\n", long_line, "cd\n"]
    assert [(s.line_from, s.line_to) for s in segs] == [(1, 1), (2, 2), (3, 3)]


def test_long_first_line_alone() -> None:
    segs = split_text("y" * 15 + "\nz\n", 10)
    assert [s.text for s in segs] == ["y" * 15 + "\n", "z\n"]


def test_bom_is_not_in_segments(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_bytes(b"\xef\xbb\xbfaaa\nbbb\n")
    names = tmp_path / "names.json"
    names.write_text('{"短": "a"}', encoding="utf-8")
    out = tmp_path / "out"
    code = main(
        ["split", "--sources", str(src), "--names", str(names), "--out", str(out), "--title", "T"]
    )
    assert code == 0
    data = (out / "短-01.txt").read_bytes()
    assert b"\xef\xbb\xbf" not in data
    assert data == "# T 短 第1段(共1段)\r\n\r\naaa\r\nbbb\r\n".encode()  # kg-split 在 Windows 寫 CRLF


def test_line_numbers_count_only_crlf_cr_lf_but_cut_like_splitlines() -> None:
    # 第 1 行中間有 U+2028:splitlines 會在那裡分行,行號只認 CRLF/CR/LF
    text = "aaa bbb\ncc\n"
    segs = split_text(text, 5)
    assert [s.text for s in segs] == ["aaa ", "bbb\n", "cc\n"]
    assert [(s.line_from, s.line_to) for s in segs] == [(1, 1), (1, 1), (2, 2)]


def test_line_numbers_mixed_breaks() -> None:
    # \r\n、\r、\n 各算一個換行
    text = "a\r\nb\rc\nd"
    segs = split_text(text, 2)
    assert [s.text for s in segs] == ["a\r\n", "b\r", "c\n", "d"]
    assert [(s.line_from, s.line_to) for s in segs] == [(1, 1), (2, 2), (3, 3), (4, 4)]


def test_crlf_file_has_same_cut_points_and_line_numbers_as_lf() -> None:
    # 同一上限:CRLF 的 \r 不計字數(與 read_text 的通用換行一致),切點與行號完全相同
    lf = split_text("aaa\nbbb\nccc\nddd\n", 8)
    crlf = split_text("aaa\r\nbbb\r\nccc\r\nddd\r\n", 8)
    assert [(s.line_from, s.line_to) for s in lf] == [(1, 2), (3, 4)]
    assert [(s.line_from, s.line_to) for s in crlf] == [(1, 2), (3, 4)]
    assert [(s.start, s.end) for s in crlf] == [(0, 10), (10, 20)]


def _reference_parts(raw: bytes, limit: int, tmp_path: Path) -> list[str]:
    """kg-split.py 的規則逐字照抄:read_text(utf-8-sig) 通用換行 + splitlines 累積。"""
    f = tmp_path / "ref.txt"
    f.write_bytes(raw)
    text = f.read_text(encoding="utf-8-sig")
    parts: list[str] = []
    cur = ""
    for ln in text.splitlines(keepends=True):
        if len(cur) + len(ln) > limit and cur:
            parts.append(cur)
            cur = ""
        cur += ln
    if cur:
        parts.append(cur)
    return parts


@pytest.mark.parametrize("limit", [3, 5, 7, 8, 10, 13, 20])
def test_cut_points_match_read_text_reference_on_mixed_breaks(tmp_path: Path, limit: int) -> None:
    raw = b"\xef\xbb\xbf" + "aa\r\nbbbb\r\nc\rddddd\ne\r\n\r\nffff gg\u2028hh\r\nii\n".encode()
    expected = _reference_parts(raw, limit, tmp_path)
    text = raw.decode("utf-8-sig")
    got = [normalize_newlines(s.text) for s in split_text(text, limit)]
    assert got == expected


def test_empty_text_has_no_segments() -> None:
    assert split_text("", 10) == []


def test_split_output_bytes(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    # 每行 5 字(含換行),上限 10 → 兩行一段
    (src / "古中醫 第一集.txt").write_bytes("甲甲甲\n乙乙乙\n丙丙丙\n".encode())
    names = tmp_path / "names.json"
    names.write_text('{"初級-第1集": "第一集"}', encoding="utf-8")
    out = tmp_path / "out"
    code = main(
        [
            "split", "--sources", str(src), "--names", str(names), "--out", str(out),
            "--title", "古中醫 體質自療師", "--limit", "10",
        ]
    )  # fmt: skip
    assert code == 0
    assert sorted(p.name for p in out.iterdir()) == ["初級-第1集-01.txt", "初級-第1集-02.txt"]
    assert (out / "初級-第1集-01.txt").read_bytes() == (
        "# 古中醫 體質自療師 初級-第1集 第1段(共2段)\r\n\r\n甲甲甲\r\n乙乙乙\r\n".encode()
    )
    assert (out / "初級-第1集-02.txt").read_bytes() == (
        "# 古中醫 體質自療師 初級-第1集 第2段(共2段)\r\n\r\n丙丙丙\r\n".encode()
    )


def test_crlf_source_splits_like_kg_split_and_writes_crlf(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    # CRLF 原檔:每行 4 字(不計 \r),上限 8 → 兩行一段;混入單獨的 \r 也算一個換行
    (src / "a.txt").write_bytes(b"aaa\r\nbbb\r\nccc\rddd\r\n")
    names = tmp_path / "names.json"
    names.write_text('{"短": "a"}', encoding="utf-8")
    out = tmp_path / "out"
    code = main(
        ["split", "--sources", str(src), "--names", str(names), "--out", str(out),
         "--title", "T", "--limit", "8"]
    )  # fmt: skip
    assert code == 0
    assert (out / "短-01.txt").read_bytes() == "# T 短 第1段(共2段)\r\n\r\naaa\r\nbbb\r\n".encode()
    assert (out / "短-02.txt").read_bytes() == "# T 短 第2段(共2段)\r\n\r\nccc\r\nddd\r\n".encode()


@pytest.mark.parametrize(
    ("files", "names_json"),
    [
        (["a.txt"], '{"短": "zzz"}'),  # 對不到
        (["abc-1.txt", "abc-2.txt"], '{"短": "abc"}'),  # 對到兩個
        (["a.txt", "b.txt"], '{"甲": "a", "乙": "zzz"}'),  # 一個對得到一個對不到
    ],
)
def test_names_mismatch_fails_and_writes_nothing(
    tmp_path: Path, files: list[str], names_json: str
) -> None:
    src = tmp_path / "src"
    src.mkdir()
    for f in files:
        (src / f).write_text("aaa\n", encoding="utf-8")
    names = tmp_path / "names.json"
    names.write_text(names_json, encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    code = main(
        ["split", "--sources", str(src), "--names", str(names), "--out", str(out), "--title", "T"]
    )
    assert code != 0
    assert list(out.iterdir()) == []
