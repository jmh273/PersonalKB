"""重新解析時舊頁次怎麼對回去(design D6)。句子全部自編;位移固定 +2 與 −3。"""

from dataclasses import astuple, replace

import pytest

from app.services.page_links.extract import extract_pages
from app.services.page_links.reconcile import match_text, reconcile
from app.services.page_links.resolve import resolve
from app.services.page_links.types import DocPages, Mark, Range, Sentence

A, B = 1, 2
DOCS = {A: DocPages(2, 71), B: DocPages(-3, 50)}


def cues(*lines: tuple[float, str]) -> list[Sentence]:
    """(秒, 文字)。"""
    found = []
    for index, (second, text) in enumerate(lines):
        extraction = extract_pages(text)
        found.append(Sentence(index, int(second * 1000), text, tuple(extraction.pages), extraction.corrected))
    return found


def run(marks: list[Mark], sentences: list[Sentence], ranges: list[Range] | None = None) -> tuple[list[Mark], list[Range]]:
    old_ranges = ranges or []

    def place(mark: Mark) -> tuple[int, int]:
        found = resolve(mark, old_ranges, A, DOCS)
        return found.document_id, found.pdf_page

    return reconcile(marks, old_ranges, sentences, place)


def parse(sentences: list[Sentence]) -> list[Mark]:
    marks = run([], sentences)[0]
    for number, mark in enumerate(marks, 1):
        mark.id = number
    return marks


def seen(marks: list[Mark], state: str = "active") -> list[tuple[int, int | None, int | None, str | None]]:
    """(秒, 講出的頁, 指定的頁, 待確認原因)。"""
    return sorted(
        (m.start_ms // 1000, m.spoken_page, m.pdf_page, m.check_reason) for m in marks if m.state == state
    )


def choose(mark: Mark, pdf_page: int) -> None:
    mark.pdf_page, mark.document_id = pdf_page, A


def hand(start: int, text: str, pdf_page: int = 9) -> Mark:
    return Mark(99, "manual", "active", start * 1000, text, 0, 0, None, A, pdf_page)


BASE = ((10, "今天先看30頁的圖"), (20, "接著翻到31頁"), (30, "下課前整理重點"), (40, "回家看40頁"))


def test_match_text_ignores_width_spaces_and_punctuation() -> None:
    assert match_text("看 ３１ 頁,好。") == match_text("看31頁好")


def test_first_parse_lists_every_mention_in_order() -> None:
    marks, _ = run([], cues((10, "31頁和40頁是不是很像"), (20, "翻到41頁,44頁,對不起")))
    assert [(m.spoken_page, m.seq, m.check_reason, m.id) for m in marks] == [
        (31, 0, None, None),
        (40, 1, None, None),
        (44, 0, "corrected", None),
    ]


def test_edits_and_deletions_survive_changes_to_other_lines() -> None:
    marks = parse(cues(*BASE))
    choose(marks[0], 50)
    marks[1].state = "deleted"
    new, _ = run(marks, cues(BASE[0], BASE[1], (30, "下課前先整理今天的重點"), BASE[3], (50, "再看55頁")))
    assert seen(new) == [(10, 30, 50, None), (40, 40, None, None), (50, 55, None, None)]
    assert seen(new, "deleted") == [(20, 31, None, None)]


def test_everything_follows_a_shift_of_twelve_seconds() -> None:
    marks = [*parse(cues(*BASE)), hand(30, "下課前整理重點")]
    choose(marks[0], 50)
    marks[1].state = "deleted"
    new, ranges = run(
        marks, cues(*((s + 12, t) for s, t in BASE)), [Range(5, B, 30000, "下課前整理重點")]
    )
    assert seen(new) == [(22, 30, 50, None), (42, None, 9, None), (52, 40, None, None)]
    assert seen(new, "deleted") == [(32, 31, None, None)]
    assert [(r.id, r.from_ms, r.check_reason) for r in ranges] == [(5, 42000, None)]
    assert [m.id for m in new if m.id is None] == []


def test_different_shifts_before_and_after_an_insertion() -> None:
    old = cues((10, "今天先看30頁的圖"), (20, "這裡很重要"), (100, "後半段看40頁"), (110, "請大家注意"))
    marks = [*parse(old), hand(20, "這裡很重要"), replace(hand(110, "請大家注意"), id=98)]
    new, _ = run(marks, cues((10, "今天先看30頁的圖"), (20, "這裡很重要"), (160, "後半段看40頁"), (170, "請大家注意")))
    assert seen(new) == [(10, 30, None, None), (20, None, 9, None), (160, 40, None, None), (170, None, 9, None)]


THRICE = ((10, "再看31頁"), (50, "再看31頁"), (90, "再看31頁"))


def test_only_the_second_of_three_identical_lines_keeps_the_edit() -> None:
    marks = parse(cues(*THRICE))
    choose(marks[1], 50)
    new, _ = run(marks, cues(*((s + 12, t) for s, t in THRICE)))
    assert [(m.id, m.start_ms, m.pdf_page) for m in sorted(new, key=lambda m: m.start_ms)] == [
        (1, 22000, None),
        (2, 62000, 50),
        (3, 102000, None),
    ]


def test_when_the_number_of_identical_lines_differs_only_nearby_ones_match() -> None:
    marks = parse(cues(*THRICE))
    choose(marks[1], 50)
    new, _ = run(marks, cues((10, "再看31頁"), (50.5, "再看31頁")))
    assert seen(new) == [(10, 31, None, None), (50, 31, 50, None)]
    assert [m.id for m in sorted(new, key=lambda m: m.start_ms)] == [1, 2]


def test_a_manual_mark_on_a_repeated_line_needs_to_be_within_one_second() -> None:
    lines = ((10, "大家看一下這張圖表"), (50, "大家看一下這張圖表"))
    new, _ = run([hand(50, lines[0][1])], cues(*lines))
    assert seen(new) == [(50, None, 9, None)]
    moved, _ = run([hand(50, lines[0][1])], cues((10, lines[0][1]), (80, lines[0][1])))
    assert seen(moved) == [(50, None, 9, "cue_missing")]


def test_a_short_line_does_not_drag_a_manual_mark_or_range_across_the_recording() -> None:
    new, ranges = run([hand(10, "好")], cues((300, "好")), [Range(5, B, 10000, "好", cue_index=0)])
    assert seen(new) == [(10, None, 9, "cue_missing")]
    assert [(r.from_ms, r.check_reason) for r in ranges] == [(10000, "cue_missing")]
    near, _ = run([hand(10, "好")], cues((10.4, "好")))
    assert seen(near) == [(10, None, 9, None)]


def test_a_reworded_line_that_still_says_the_page_is_the_same_line() -> None:
    marks = parse(cues((10, "看30頁")))
    choose(marks[0], 50)
    new, _ = run(marks, cues((10.5, "我們來看30頁這張")))
    assert [(m.id, m.cue_text, m.pdf_page, m.check_reason) for m in new] == [(1, "我們來看30頁這張", 50, None)]


def test_a_chosen_page_is_kept_when_the_line_now_says_another_page() -> None:
    marks = parse(cues((10, "看30頁")))
    choose(marks[0], 34)  # 印刷 32
    new, _ = run(marks, cues((10, "看35頁")))
    assert [(m.id, m.pdf_page, m.check_reason) for m in new] == [(1, 34, "cue_changed")]
    again, _ = run(new, cues((10, "看35頁"), (60, "多了一句")))  # 再一次也不會多出 35
    assert [(m.id, m.pdf_page) for m in again] == [(1, 34)]


def test_no_flag_when_the_new_page_lands_on_the_users_page() -> None:
    marks = parse(cues((10, "看30頁")))
    choose(marks[0], 37)  # 35 + 2
    new, _ = run(marks, cues((10, "看35頁")))
    assert [(m.pdf_page, m.check_reason) for m in new] == [(37, None)]


def test_a_chosen_document_keeps_the_page_the_user_saw() -> None:
    marks = parse(cues((10, "看30頁")))
    marks[0].document_id = B  # 30 − 3 = 27
    new, _ = run(marks, cues((10, "看35頁")))
    assert [(m.document_id, m.pdf_page, m.check_reason) for m in new] == [(B, 27, "cue_changed")]


def test_a_deleted_mark_whose_line_now_says_another_page() -> None:
    marks = parse(cues((10, "看30頁")))
    marks[0].state = "deleted"
    new, _ = run(marks, cues((10, "看35頁")))
    assert seen(new) == [(10, 35, None, None)]
    assert seen(new, "deleted") == [(10, 30, None, None)]


def test_a_manual_mark_and_a_range_follow_a_reworded_line() -> None:
    new, ranges = run(
        [hand(10, "我們翻到下一張")], cues((10.2, "我們翻到下一張圖")), [Range(5, B, 10000, "我們翻到下一張")]
    )
    assert seen(new) == [(10, None, 9, "cue_changed")]
    assert [(r.cue_text, r.check_reason) for r in ranges] == [("我們翻到下一張圖", "cue_changed")]


def test_a_vanished_line() -> None:
    marks = parse(cues(*BASE))
    choose(marks[0], 50)
    marks[1].state = "deleted"
    marks[2].state = "detached"
    new, _ = run([*marks, hand(20, "接著翻到31頁")], cues((200, "完全不同的內容")))
    assert seen(new) == [(10, 30, 50, "cue_missing"), (20, None, 9, "cue_missing")]
    assert seen(new, "deleted") == [(20, 31, None, None)]
    assert seen(new, "detached") == [(40, 40, None, None)]
    assert {m.cue_index for m in new} == {None}


def test_confirmed_marks_stay_confirmed() -> None:
    marks = parse(cues((10, "翻到41頁,44頁,對不起")))
    marks[0].check_reason = None
    new, _ = run(marks, cues((10, "翻到41頁,44頁,對不起"), (20, "下一段")))
    assert seen(new) == [(10, 44, None, None)]


def test_a_second_run_changes_nothing() -> None:
    marks = [*parse(cues(*BASE, (60, "再看31頁"), (70, "再看31頁"))), hand(30, "下課前整理重點")]
    choose(marks[0], 50)
    marks[1].state = "deleted"
    sentences = cues((11, "今天先看36頁的圖"), (80, "再看31頁"))
    ranges = [Range(5, B, 30000, "下課前整理重點")]
    first, first_ranges = run(marks, sentences, ranges)
    for number, mark in enumerate(first, 200):
        mark.id = mark.id or number
    second, second_ranges = run(first, sentences, first_ranges)
    assert sorted(map(astuple, second), key=repr) == sorted(map(astuple, first), key=repr)
    assert second_ranges == first_ranges


def test_two_ranges_landing_on_the_same_time_leave_the_later_one() -> None:
    ranges = [Range(5, B, 10000, "甲句甲句甲句"), Range(6, A, 20000, "乙句乙句乙句")]
    _, found = run([], cues((15, "甲句甲句甲句"), (15, "乙句乙句乙句")), ranges)
    assert [(r.id, r.document_id) for r in found] == [(6, A)]


# --- 原本就找不到句子的列(`cue_index` 為 NULL)不可搶走仍有句子的列 ---

R = "再回頭看30頁"
TALK = "閒聊一句話而已"
TWICE = ((10, R), (20, R), (40, TALK))


def update(
    marks: list[Mark], *lines: tuple[float, str], ranges: list[Range] | None = None
) -> tuple[list[Mark], list[Range]]:
    new, kept = run(marks, cues(*lines), ranges)
    for number, mark in enumerate(new, 200):
        mark.id = mark.id or number
    return new, kept


def test_a_missing_deleted_row_does_not_count_among_the_repeats() -> None:
    marks = parse(cues(*TWICE))
    marks[0].state = "deleted"
    marks, _ = update(marks, (10, "改成別的話"), (20, R), (40, TALK))
    marks, _ = update(marks, (10, "改成別的話"), (20, R), (40, TALK), (60, R))
    assert seen(marks) == [(20, 30, None, None), (60, 30, None, None)]


def test_a_missing_chosen_page_does_not_jump_to_another_repeat() -> None:
    marks = parse(cues(*TWICE))
    choose(marks[0], 30)
    marks, _ = update(marks, (20, R), (40, TALK))
    marks, _ = update(marks, (20, R), (40, TALK), (60, R))
    assert seen(marks) == [(10, 30, 30, "cue_missing"), (20, 30, None, None), (60, 30, None, None)]


def test_a_missing_manual_mark_and_range_stay_away_from_the_other_repeats() -> None:
    manual = replace(hand(10, R), cue_repeats=2)
    ranges = [Range(5, B, 10000, R, cue_repeats=2, cue_index=0)]
    marks, ranges = update([*parse(cues(*TWICE)), manual], (20, R), (40, TALK), ranges=ranges)
    marks, ranges = update(marks, (20, R), (40, TALK), (60, R), ranges=ranges)
    assert seen(marks) == [(10, None, 9, "cue_missing"), (20, 30, None, None), (60, 30, None, None)]
    assert [(r.from_ms, r.check_reason, r.cue_index) for r in ranges] == [(10000, "cue_missing", None)]


def test_a_line_that_returns_to_its_time_takes_its_missing_rows_back() -> None:
    marks = parse(cues(*TWICE))
    choose(marks[0], 50)
    ranges = [Range(5, B, 10000, R, cue_repeats=2, cue_index=0)]
    marks, ranges = update(marks, (20, R), (40, TALK), ranges=ranges)
    marks, ranges = update(marks, *TWICE, ranges=ranges)
    assert seen(marks) == [(10, 30, 50, None), (20, 30, None, None)]
    assert [(r.from_ms, r.check_reason, r.cue_index) for r in ranges] == [(10000, None, 0)]


def test_a_unique_line_that_returns_after_a_shift_takes_its_missing_row_back() -> None:
    marks = parse(cues((10, "看55頁"), (40, "看40頁")))
    choose(marks[0], 50)
    marks, _ = update(marks, (40, "看40頁"))
    marks, _ = update(marks, (22, "看55頁"), (52, "看40頁"))
    assert seen(marks) == [(22, 55, 50, None), (52, 40, None, None)]


@pytest.mark.parametrize("repeats", [1, 2])
def test_a_missing_row_never_takes_the_line_a_present_row_owns(repeats: int) -> None:
    present = replace(parse(cues((10, R)))[0], cue_repeats=repeats)
    missing = replace(present, id=2, start_ms=100_000, cue_index=None, cue_repeats=1)
    choose(missing, 50)
    marks, _ = update([present, missing], (10, R))
    assert [(m.id, m.start_ms // 1000, m.pdf_page, m.cue_index) for m in sorted(marks, key=lambda m: m.start_ms)] == [
        (1, 10, None, 0),
        (2, 100, 50, None),
    ]
