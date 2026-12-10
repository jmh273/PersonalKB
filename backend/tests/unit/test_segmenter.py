"""切段規則(design D3)。預期值皆由規則手算:句子以 10 個相同字組成,目標段長與重疊句數由測試傳入。"""

from app.services.index.segmenter import (
    OVERLAP_SENTENCES,
    SEGMENTER,
    TARGET_CHARS,
    Sentence,
    segment,
    sentences_from_transcript,
)


def plain(*lengths: int) -> list[Sentence]:
    return [Sentence("甲" * n, None, None) for n in lengths]


def ranges(sentences: list[Sentence], target: int, overlap: int) -> list[tuple[int | None, int | None]]:
    return [(s.sentence_from, s.sentence_to) for s in segment(sentences, target, overlap)]


def test_constants_are_the_documented_starting_point() -> None:
    assert (TARGET_CHARS, OVERLAP_SENTENCES, SEGMENTER) == (500, 1, "recording/1")


def test_a_segment_is_made_of_whole_sentences() -> None:
    sentences = [Sentence(chr(0x7532 + i) * (7 + i), None, None) for i in range(6)]
    for target in (5, 12, 20, 33):
        for overlap in (0, 1, 2):
            for seg in segment(sentences, target, overlap):
                assert seg.sentence_from is not None and seg.sentence_to is not None
                expected = [s.text for s in sentences[seg.sentence_from : seg.sentence_to + 1]]
                assert seg.text.split("\n") == expected


def test_accumulates_until_the_target_is_reached_no_overlap() -> None:
    assert ranges(plain(10, 10, 10, 10), 25, 0) == [(0, 2), (3, 3)]


def test_overlap_one_sentence() -> None:
    assert ranges(plain(10, 10, 10, 10, 10), 25, 1) == [(0, 2), (2, 4)]


def test_one_sentence_per_segment_still_advances() -> None:
    assert ranges(plain(10, 10, 10), 5, 1) == [(0, 0), (1, 1), (2, 2)]


def test_an_overlong_sentence_stays_whole_in_its_own_segment() -> None:
    sentences = plain(40, 10, 10)
    segments = segment(sentences, 25, 1)
    assert [(s.sentence_from, s.sentence_to) for s in segments] == [(0, 0), (1, 2)]
    assert segments[0].text == "甲" * 40
    assert "甲" * 40 not in segments[1].text


def test_seq_counts_from_zero_and_no_sentences_means_no_segments() -> None:
    assert [s.seq for s in segment(plain(10, 10, 10), 5, 1)] == [0, 1, 2]
    assert segment([], 25, 1) == []


def test_segment_time_spans_first_start_to_last_end() -> None:
    sentences = [
        Sentence("甲" * 10, 0, 1500),
        Sentence("甲" * 10, 1500, 3000),
        Sentence("甲" * 10, 3200, 5000),
        Sentence("甲" * 10, 5000, 9000),
    ]
    first, second = segment(sentences, 25, 1)
    assert (first.sentence_from, first.sentence_to, first.start_ms, first.end_ms) == (0, 2, 0, 5000)
    assert (second.sentence_from, second.sentence_to, second.start_ms, second.end_ms) == (2, 3, 3200, 9000)


def test_without_time_every_segment_has_sentence_range_but_no_time() -> None:
    segments = segment(plain(10, 10, 10, 10), 25, 1)
    assert [(s.sentence_from, s.sentence_to) for s in segments] == [(0, 2), (2, 3)]
    assert all(s.start_ms is None and s.end_ms is None for s in segments)


def test_unused_position_fields_are_empty() -> None:
    seg = segment(plain(10), 25, 1)[0]
    assert (seg.page, seg.heading_path, seg.line_from, seg.line_to) == (None, None, None, None)


def test_sentences_skip_blank_lines_strip_bom_and_whitespace() -> None:
    result = sentences_from_transcript("﻿甲\r\n\r\n 乙 \r\n", None, False)
    assert [s.text for s in result] == ["甲", "乙"]


def test_timed_sentences_take_the_matching_cue_time() -> None:
    result = sentences_from_transcript("甲\n乙\n", [(0, 1000), (1500, 3000)], True)
    assert [(s.start_ms, s.end_ms) for s in result] == [(0, 1000), (1500, 3000)]


def test_cues_with_decreasing_starts_give_no_time_at_all() -> None:
    cues = [(0, 500), (2000, 2500), (1500, 1800)]
    result = sentences_from_transcript("甲\n乙\n丙\n", cues, True)
    assert [(s.start_ms, s.end_ms) for s in result] == [(None, None)] * 3


def test_not_timed_gives_no_time_even_with_cues() -> None:
    result = sentences_from_transcript("甲\n乙\n", [(0, 1000), (1500, 3000)], False)
    assert [(s.start_ms, s.end_ms) for s in result] == [(None, None)] * 2
