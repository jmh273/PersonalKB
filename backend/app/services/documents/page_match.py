"""更新來源時,舊檔的頁對到新檔的哪一頁(pdf-ocr D8):純函式。

輸入是兩檔各頁畫面的識別(依 PDF 頁序;None = 算不出來,永遠不配對),回傳舊 pdf_page → 新 pdf_page,一對一。

1. 識別在兩檔都只出現一次 → 配對(這些是錨點)。
2. 重複的頁依「識別、前一個錨點、後一個錨點」分組;兩檔同一組張數相同 → 依先後順序配對。
3. 張數不同 → 只配同頁碼的。
張數相同時用順序而不是先看同頁碼:兩張相同的頁前面插入一頁後,同頁碼優先會把前後配反。
"""

from collections import Counter, defaultdict
from collections.abc import Collection, Sequence

Group = tuple[str, str | None, str | None]  # (識別, 前一個錨點, 後一個錨點)


def _groups(pages: Sequence[str | None], anchors: Collection[int]) -> dict[Group, list[int]]:
    """錨點以外的頁分組;錨點用它的識別代表(兩檔一致),None = 檔頭或檔尾。"""
    before: list[str | None] = []
    last: str | None = None
    for pdf_page, identity in enumerate(pages, 1):
        before.append(last)
        if pdf_page in anchors:
            last = identity
    grouped: dict[Group, list[int]] = defaultdict(list)
    following: str | None = None
    for pdf_page in range(len(pages), 0, -1):
        identity = pages[pdf_page - 1]
        if pdf_page in anchors:
            following = identity
        elif identity is not None:
            grouped[(identity, before[pdf_page - 1], following)].insert(0, pdf_page)
    return grouped


def match_pages(old: Sequence[str | None], new: Sequence[str | None]) -> dict[int, int]:
    old_count, new_count = Counter(old), Counter(new)
    new_at = {identity: pdf_page for pdf_page, identity in enumerate(new, 1)}
    result = {
        pdf_page: new_at[identity]
        for pdf_page, identity in enumerate(old, 1)
        if identity is not None and old_count[identity] == 1 and new_count[identity] == 1
    }
    new_groups = _groups(new, set(result.values()))
    unequal: list[tuple[str, list[int]]] = []
    for key, old_pages in _groups(old, set(result)).items():
        new_pages = new_groups.get(key, [])
        if len(old_pages) == len(new_pages):
            result.update(zip(old_pages, new_pages, strict=True))
        else:
            unequal.append((key[0], old_pages))
    used = set(result.values())
    for identity, old_pages in unequal:
        for pdf_page in old_pages:
            if pdf_page <= len(new) and new[pdf_page - 1] == identity and pdf_page not in used:
                result[pdf_page] = pdf_page
                used.add(pdf_page)
    return result
