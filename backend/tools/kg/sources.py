"""讀原檔與名稱對照(檔案系統那一層)。"""

import hashlib
import json
from pathlib import Path


class ToolError(Exception):
    """可預期的使用錯誤;訊息直接印給使用者。"""


def load_names(path: Path) -> dict[str, str]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ToolError(f"讀不了名稱對照 {path}:{exc}") from exc
    if not isinstance(raw, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v for k, v in raw.items()
    ):
        raise ToolError("名稱對照必須是 {短名: 原檔名關鍵字} 的物件")
    return dict(raw)


def resolve_names(sources: Path, names: dict[str, str]) -> dict[str, Path]:
    """每個短名 MUST 恰好對到 sources 第一層一個 *.txt;否則一次列出所有問題。"""
    if not sources.is_dir():
        raise ToolError(f"原檔資料夾不存在:{sources}")
    files = sorted(sources.glob("*.txt"))
    problems: list[str] = []
    resolved: dict[str, Path] = {}
    for short, keyword in names.items():
        hits = [f for f in files if keyword in f.name]
        if len(hits) == 1:
            resolved[short] = hits[0]
        elif not hits:
            problems.append(f"短名 {short}:找不到檔名含「{keyword}」的 txt")
        else:
            listed = "、".join(f.name for f in hits)
            problems.append(f"短名 {short}:檔名含「{keyword}」的 txt 有 {len(hits)} 個({listed})")
    if problems:
        raise ToolError("\n".join(problems))
    return resolved


def read_source(path: Path) -> tuple[str, str]:
    """回傳 (去掉 BOM 的文字, 原檔位元組的 SHA-256)。"""
    data = path.read_bytes()
    return data.decode("utf-8-sig"), hashlib.sha256(data).hexdigest()
