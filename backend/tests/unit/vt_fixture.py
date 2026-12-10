"""VoiceTranscribe 形狀的來源資料夾夾具(測試用)。

產生端的形狀(讀過 VoiceTranscribe 的 srt.py、txt.py、manifest.py):TXT 與 SRT 都是
UTF-8 BOM + CRLF;manifest 的鍵是 `started_at`(本地時間、不帶時區)與 `total_duration_s`。
"""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

from httpx import AsyncClient


def fmt_srt_time(ms: int) -> str:
    seconds, millis = divmod(ms, 1000)
    minutes, secs = divmod(seconds, 60)
    hours, mins = divmod(minutes, 60)
    return f"{hours:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def srt_bytes(cues: Sequence[tuple[int, int, str]]) -> bytes:
    blocks = [
        f"{i}\r\n{fmt_srt_time(start)} --> {fmt_srt_time(end)}\r\n{text}\r\n"
        for i, (start, end, text) in enumerate(cues, start=1)
    ]
    return b"\xef\xbb\xbf" + "\r\n".join(blocks).encode("utf-8")


def txt_bytes(lines: Sequence[str]) -> bytes:
    return b"\xef\xbb\xbf" + "".join(line + "\r\n" for line in lines).encode("utf-8")


def make_group(
    folder: Path,
    prefix: str,
    *,
    lines: Sequence[str] = ("甲", "乙"),
    cues: Sequence[tuple[int, int, str]] | None = None,
    mp3: bytes | None = None,
    manifest: dict[str, object] | None = None,
) -> dict[str, Path]:
    """寫出 `<prefix>.audio.mp3` 與 `.polished.txt`;cues 不是 None 時另寫 `.polished.srt`。

    回傳角色 → 路徑。cues 預設 None(不寫 SRT);要一對一的 SRT 傳 `cues=aligned_cues(lines)`。
    """
    folder.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    paths["audio"] = folder / f"{prefix}.audio.mp3"
    paths["audio"].write_bytes(mp3 if mp3 is not None else b"ID3" + prefix.encode("utf-8") + bytes(range(50)))
    paths["polished_txt"] = folder / f"{prefix}.polished.txt"
    paths["polished_txt"].write_bytes(txt_bytes(lines))
    if cues is not None:
        paths["polished_srt"] = folder / f"{prefix}.polished.srt"
        paths["polished_srt"].write_bytes(srt_bytes(cues))
    if manifest is not None:
        (folder / f"{prefix}.manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return paths


def aligned_cues(lines: Sequence[str]) -> list[tuple[int, int, str]]:
    return [(i * 1000, i * 1000 + 800, text) for i, text in enumerate(lines)]


def snapshot_folder(folder: Path) -> list[tuple[str, int, int, str]]:
    """(檔名, 大小, st_mtime_ns, SHA-256) 的排序清單;只看第一層檔案。"""
    rows = []
    for path in sorted(folder.iterdir()):
        if path.is_file():
            stat = path.stat()
            rows.append((path.name, stat.st_size, stat.st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest()))
    return rows


async def import_prefix(client: AsyncClient, folder: Path, prefix: str, category_id: int) -> int:
    """走 API 匯入一組,回傳 item id(失敗就讓測試當場失敗)。"""
    response = await client.post(
        "/api/v1/imports/",
        json={"source_dir": str(folder), "prefixes": [prefix], "category_id": category_id},
    )
    assert response.status_code == 200, response.text
    result = response.json()[0]
    assert result["error"] is None, result
    return int(result["item_id"])


async def new_category(client: AsyncClient, name: str) -> int:
    response = await client.post("/api/v1/categories/", json={"name": name})
    assert response.status_code == 201, response.text
    return int(response.json()["id"])
