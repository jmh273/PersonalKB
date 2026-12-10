"""合併排序(純函式,design D9):各路保底,再以 Reciprocal Rank Fusion 補滿。照 ReplyMocs 45b43c5 的 fusion.py。"""

from collections.abc import Sequence

RRF_K = 60
RESERVED_PER_ROUTE = 3


def rrf_merge(
    bm25: Sequence[int],
    vector: Sequence[int],
    top_n: int,
    k: int = RRF_K,
    reserved: int = RESERVED_PER_ROUTE,
) -> list[tuple[int, float]]:
    """兩路各自的 id 名次(由第 1 名起)合併。

    先依序放入向量路與字面路各自的前 `reserved` 名(去重),剩餘名額依 RRF 分數
    (Σ 1/(k + 名次))補滿到 `top_n`。回傳依分數由高到低(同分以 id 小者在前)。
    純 RRF 下只出現在一路的段落幾乎進不了前 N 名,所以每路的頭幾名要保底。
    """
    scores: dict[int, float] = {}
    for ranking in (bm25, vector):
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    chosen: list[int] = []
    for ranking in (vector, bm25):
        for item in ranking[:reserved]:
            if item not in chosen and len(chosen) < top_n:
                chosen.append(item)
    for item in sorted(scores, key=lambda i: (-scores[i], i)):
        if len(chosen) >= top_n:
            break
        if item not in chosen:
            chosen.append(item)
    chosen.sort(key=lambda i: (-scores[i], i))
    return [(item, scores[item]) for item in chosen]
