"""出處代號的抽取與驗證(純函式,design D10)。

抽取:括號(`[]`、`［］`、`【】`、`〔〕`、半形 `()`、全形 `（）`,各配對應的右括號)內**只有代號**
(可多個,以 `,`、`，`、`、` 分隔)時才算;代號是 `S`/`s`/`Ｓ`/`ｓ` 加 ASCII 或全形數字,
NFKC 正規化後取整數(去掉前導 0)。正規式照 ReplyMocs `postprocess.py`(`R`/`L` 換成 `S`)。

驗證:`found=False` → `not_found`(答案文字丟棄)。`found=True`:任何代號不在 `1..ledger_size`
→ `blocked`(列出越界代號);沒有任何代號 → `blocked`;否則 `answered`,代號括號一律改寫成
`[S<n>]`(多個時拆成相鄰的 `[S1][S3]`),前端只需辨認這一種形式。

射程:不在括號內的裸代號(`S4`)不抽取 — 它不會變成可點的出處,但也不會被擋;括號內混了其他文字
(`[見 S4]`)同樣不抽取。
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

_CODE = r"[SsＳｓ][0-9０-９]+"
_BODY = rf"\s*{_CODE}(?:\s*[,，、]\s*{_CODE})*\s*"
_PAIRS = (("\\[", "\\]"), ("［", "］"), ("【", "】"), ("〔", "〕"), ("\\(", "\\)"), ("（", "）"))
_BRACKET = re.compile("|".join(f"{left}{_BODY}{right}" for left, right in _PAIRS))
_TOKEN = re.compile(_CODE)


@dataclass(frozen=True)
class Verdict:
    status: Literal["answered", "not_found", "blocked"]
    answer: str | None
    reason: str | None
    # 被引用的代號(整數),依第一次出現的順序、不重複;只有 answered 才有內容。
    cited: list[int] = field(default_factory=list)


def _codes_of(bracket_text: str) -> list[int]:
    return [int(unicodedata.normalize("NFKC", token)[1:]) for token in _TOKEN.findall(bracket_text)]


def verify(found: bool, answer: str, ledger_size: int) -> Verdict:
    if not found:
        return Verdict("not_found", None, None)
    seen: list[int] = []
    for match in _BRACKET.finditer(answer):
        for code in _codes_of(match.group(0)):
            if code not in seen:
                seen.append(code)
    invalid = [code for code in seen if not 1 <= code <= ledger_size]
    if invalid:
        return Verdict("blocked", None, "回答引用了不存在的出處:" + "、".join(f"S{c}" for c in invalid))
    if not seen:
        return Verdict("blocked", None, "回答沒有附出處")
    rewritten = _BRACKET.sub(
        lambda m: "".join(f"[S{code}]" for code in _codes_of(m.group(0))), answer
    )
    return Verdict("answered", rewritten, None, seen)
