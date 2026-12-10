import pytest

from app.services.library.transcripts import (
    Cue,
    TranscriptError,
    align,
    decode_text,
    parse_srt,
    parse_txt,
    starts_non_decreasing,
)


def _cues(*texts: str) -> list[Cue]:
    return [Cue(i * 1000, i * 1000 + 500, text) for i, text in enumerate(texts)]


# --- 對齊 ---


def test_align_normal_one_to_one() -> None:
    assert align(["甲", "乙"], _cues("甲", "乙")) is True


def test_align_same_line_count_but_one_line_differs() -> None:
    assert align(["甲", "乙"], _cues("甲", "丙")) is False


def test_align_different_line_count() -> None:
    assert align(["甲", "乙", "丙"], _cues("甲", "乙")) is False


def test_align_without_srt() -> None:
    assert align(["甲", "乙"], None) is False


def test_align_multiline_srt_block_is_joined_with_one_space() -> None:
    cues = parse_srt("1\n00:00:01,000 --> 00:00:02,000\n你\n好\n")
    assert align(parse_txt("你 好\n"), cues) is True


def test_align_same_lines_in_different_order_is_not_aligned() -> None:
    assert align(["乙", "甲"], _cues("甲", "乙")) is False


def test_align_does_not_ignore_whitespace_inside_a_line() -> None:
    assert align(["你好"], _cues("你 好")) is False


# --- SRT 解析 ---


def test_srt_bom_crlf_comma() -> None:
    text = "﻿1\r\n00:00:01,000 --> 00:00:02,500\r\n你好\r\n\r\n"
    assert parse_srt(text) == [(1000, 2500, "你好")]


def test_srt_lf_and_period_milliseconds() -> None:
    assert parse_srt("1\n00:01:02.300 --> 00:01:04.000\n世界\n") == [(62300, 64000, "世界")]


def test_srt_without_index_line() -> None:
    assert parse_srt("00:00:01,000 --> 00:00:02,000\n甲\n") == [(1000, 2000, "甲")]


def test_srt_empty_text_block_is_skipped() -> None:
    text = "1\n00:00:01,000 --> 00:00:02,000\n甲\n\n2\n00:00:03,000 --> 00:00:04,000\n\n\n3\n00:00:05,000 --> 00:00:06,000\n乙\n"
    assert parse_srt(text) == [(1000, 2000, "甲"), (5000, 6000, "乙")]


def test_srt_end_before_start_uses_start_as_end() -> None:
    assert parse_srt("1\n00:00:05,000 --> 00:00:04,000\n甲\n") == [(5000, 5000, "甲")]


def test_srt_second_block_without_time_line_fails() -> None:
    with pytest.raises(TranscriptError):
        parse_srt("1\n00:00:01,000 --> 00:00:02,000\n甲\n\n2\n只有文字沒有時間\n")


# --- 解碼 ---


def test_decode_utf8_with_bom() -> None:
    assert decode_text(b"\xef\xbb\xbf" + "會議".encode()) == "會議"


def test_decode_utf8_without_bom() -> None:
    assert decode_text("會議".encode()) == "會議"


def test_decode_utf16le_with_bom() -> None:
    assert decode_text(b"\xff\xfe" + "會議".encode("utf-16-le")) == "會議"


def test_decode_cp950() -> None:
    # 「會議紀錄」的 Big5 位元組(查碼表):會=B7 7C、議=C4 B3、紀=AC F6、錄=BF FD
    assert decode_text(bytes.fromhex("b77cc4b3acf6bffd")) == "會議紀錄"


def test_decode_undecodable_bytes_fail() -> None:
    with pytest.raises(TranscriptError) as info:
        decode_text(b"\x81\x20\xfe")
    assert "編碼" in str(info.value)


def test_decode_utf16le_without_bom_fails_because_of_nul() -> None:
    with pytest.raises(TranscriptError):
        decode_text(b"a\x00b\x00")


# --- 時間不遞減 ---


def test_starts_non_decreasing() -> None:
    assert starts_non_decreasing([0, 1000, 1000]) is True
    assert starts_non_decreasing([0, 2000, 1500]) is False
