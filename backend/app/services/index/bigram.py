"""二字詞全文比對(純函式,design D9):斷詞與記憶體內的 BM25 索引。照 ReplyMocs 45b43c5 的 bigram.py。

候選集合由呼叫端先算好(所選分類內且向量最新的段落),索引只對候選計分:被排除的高分段落不會佔掉名額。
"""

import math
import re
from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import dataclass

K1 = 1.2
B = 0.75
TITLE_WEIGHT = 2

_SEPARATOR = re.compile(r"[^0-9A-Za-z一-鿿]+")


def tokenize(text: str) -> list[str]:
    """非中英數字元當分隔,每段取相鄰兩字;單字的段落保留單字。"""
    tokens: list[str] = []
    for part in _SEPARATOR.split(text.lower()):
        if not part:
            continue
        if len(part) == 1:
            tokens.append(part)
            continue
        tokens.extend(part[i : i + 2] for i in range(len(part) - 1))
    return tokens


@dataclass(frozen=True)
class Doc:
    id: int
    title: str
    content: str


class Bm25Index:
    def __init__(self, docs: Iterable[Doc]) -> None:
        self._postings: dict[str, list[tuple[int, int]]] = {}
        self._lengths: dict[int, int] = {}
        for doc in docs:
            counts: Counter[str] = Counter()
            for token in tokenize(doc.title):
                counts[token] += TITLE_WEIGHT
            counts.update(tokenize(doc.content))
            self._lengths[doc.id] = sum(counts.values())
            for token, tf in counts.items():
                self._postings.setdefault(token, []).append((doc.id, tf))
        total = sum(self._lengths.values())
        self._avg_len = total / len(self._lengths) if self._lengths else 0.0

    def __len__(self) -> int:
        return len(self._lengths)

    def search(
        self, query: str, candidates: Collection[int], limit: int = 50
    ) -> list[tuple[int, float]]:
        """回傳 [(段落 id, 分數)],分數由高到低、同分以 id 小者在前;只計候選集合內的段落。"""
        n = len(self._lengths)
        scores: dict[int, float] = {}
        for term in set(tokenize(query)):
            postings = self._postings.get(term)
            if not postings:
                continue
            idf = math.log(1 + (n - len(postings) + 0.5) / (len(postings) + 0.5))
            for doc_id, tf in postings:
                if doc_id not in candidates:
                    continue
                norm = 1 - B + B * self._lengths[doc_id] / self._avg_len
                scores[doc_id] = scores.get(doc_id, 0.0) + idf * tf * (K1 + 1) / (tf + K1 * norm)
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return ranked[:limit]
