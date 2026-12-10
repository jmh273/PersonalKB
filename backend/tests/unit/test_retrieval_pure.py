"""嵌入文字、二字詞 BM25、RRF 合併(純函式)。預期值手算。"""

from app.services.index.bigram import Bm25Index, Doc, tokenize
from app.services.index.embed_text import document_text, query_text, text_sha256
from app.services.index.fusion import rrf_merge


def test_document_and_query_prefix() -> None:
    assert document_text("會議", "週會", "預算下週審查") == "title: 會議 / 週會 | text: 預算下週審查"
    assert query_text("預算") == "task: search result | query: 預算"


def test_sha256_is_over_utf8_text() -> None:
    assert text_sha256("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_tokenize_takes_adjacent_pairs_and_keeps_lone_characters() -> None:
    assert tokenize("王明說預算") == ["王明", "明說", "說預", "預算"]
    assert tokenize("A 王") == ["a", "王"]


def test_bm25_only_scores_candidates() -> None:
    docs = [
        Doc(1, "週會", "預算預算預算審查"),
        Doc(2, "講座", "天氣很好"),
        Doc(3, "週會", "預算審查在週三"),
    ]
    index = Bm25Index(docs)
    everything = index.search("預算審查", {1, 2, 3})
    assert everything[0][0] == 1  # 對照組:1 號分數最高,所以下面排除它才有意義
    restricted = index.search("預算審查", {2, 3})
    assert [doc_id for doc_id, _ in restricted] == [3]
    assert index.search("預算審查", set()) == []


def test_rrf_reserves_the_top_of_each_route() -> None:
    merged = rrf_merge(bm25=[1, 2, 3, 4, 5], vector=[6, 7, 8, 9, 10], top_n=8, reserved=3)
    assert [item for item, _ in merged] == [1, 6, 2, 7, 3, 8, 4, 9]


def test_an_item_found_only_by_the_literal_route_is_kept() -> None:
    # 1..9 兩路都找到(分數高),100 只有字面路第 1 名;沒有保底時它進不了前 8。
    bm25 = [100, *range(1, 10)]
    vector = list(range(1, 10))
    without_reserve = rrf_merge(bm25, vector, top_n=8, reserved=0)
    assert 100 not in [item for item, _ in without_reserve]
    with_reserve = rrf_merge(bm25, vector, top_n=8, reserved=3)
    assert 100 in [item for item, _ in with_reserve]


def test_an_item_found_only_by_the_semantic_route_is_kept() -> None:
    # 1..9 兩路都找到(分數高);200 在向量路第 1 名、字面路排在很後面(第 40 名,實際上不會進前 8)。
    # 對照組:沒有保底時 200 進不了前 8;有保底時它必須留下。
    bm25 = [*range(1, 10), *range(300, 330), 200]
    vector = [200, *range(1, 10)]
    without_reserve = rrf_merge(bm25, vector, top_n=8, reserved=0)
    assert 200 not in [item for item, _ in without_reserve]
    with_reserve = rrf_merge(bm25, vector, top_n=8, reserved=3)
    assert 200 in [item for item, _ in with_reserve]
