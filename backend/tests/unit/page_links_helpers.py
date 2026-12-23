"""頁次連結測試的共用夾具。逐字稿全部自編;位移固定 +2 與 −3。"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from httpx import AsyncClient, Response

from tests.unit.recognition_helpers import Stored, add_pdf, scanned_pdf
from tests.unit.vt_fixture import import_prefix, make_group, new_category

ITEMS = "/api/v1/items/"
PLUS = 2
MINUS = -3

LINES: tuple[tuple[int, str], ...] = (
    (10, "今天先看30頁的圖"),
    (20, "接著翻到31頁"),
    (30, "下課前整理重點"),
    (40, "回家看40頁"),
)


def _cues(lines: Sequence[tuple[int, str]]) -> list[tuple[int, int, str]]:
    return [(second * 1000, second * 1000 + 800, text) for second, text in lines]


@dataclass
class Recording:
    client: AsyncClient
    item_id: int
    source: Path
    prefix: str

    @property
    def url(self) -> str:
        return f"{ITEMS}{self.item_id}/page-links"

    async def read(self) -> dict[str, Any]:
        return _ok(await self.client.get(self.url))

    async def link(self, *documents: Stored) -> dict[str, Any]:
        body = {"document_ids": [d.item_id for d in documents]}
        return _ok(await self.client.post(f"{self.url}/documents", json=body))

    async def unlink(self, document: Stored) -> dict[str, Any]:
        return _ok(await self.client.delete(f"{self.url}/documents/{document.item_id}"))

    async def order(self, *documents: Stored) -> dict[str, Any]:
        body = {"document_ids": [d.item_id for d in documents]}
        return _ok(await self.client.put(f"{self.url}/documents", json=body))

    async def patch(self, mark_id: int, **values: object) -> dict[str, Any]:
        return _ok(await self.client.patch(f"{self.url}/marks/{mark_id}", json=values))

    async def delete(self, mark_id: int) -> dict[str, Any]:
        return _ok(await self.client.delete(f"{self.url}/marks/{mark_id}"))

    async def add(self, cue_index: int, second: int, document: Stored, pdf_page: int) -> Response:
        body = {
            "cue_index": cue_index,
            "start_ms": second * 1000,
            "document_id": document.item_id,
            "pdf_page": pdf_page,
        }
        return await self.client.post(f"{self.url}/marks", json=body)

    async def range_from(self, cue_index: int, second: int, document: Stored) -> dict[str, Any]:
        body = {"cue_index": cue_index, "start_ms": second * 1000, "document_id": document.item_id}
        return _ok(await self.client.post(f"{self.url}/ranges", json=body))

    async def update(self, lines: Sequence[tuple[int, str]] | None) -> None:
        """換掉來源的逐字稿(None = 沒有 SRT)再走 `update-from-source`。"""
        srt = self.source / f"{self.prefix}.polished.srt"
        texts = [text for _second, text in lines or ((0, "只剩文字"),)]
        make_group(self.source, self.prefix, lines=texts, cues=None if lines is None else _cues(lines))
        if lines is None:
            srt.unlink()
        response = await self.client.post(f"{ITEMS}{self.item_id}/update-from-source")
        assert response.status_code == 200, response.text


def _ok(response: Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    return dict(response.json())


async def recording(
    client: AsyncClient, tmp_path: Path, name: str = "課", lines: Sequence[tuple[int, str]] | None = LINES
) -> Recording:
    category = await new_category(client, f"錄音-{name}")
    source = tmp_path / f"src-{name}"
    texts = [text for _second, text in lines or ((0, "只有文字"),)]
    make_group(source, name, lines=texts, cues=None if lines is None else _cues(lines))
    return Recording(client, await import_prefix(client, source, name, category), source, name)


async def set_offset(client: AsyncClient, document: Stored, offset: int | None) -> None:
    response = await client.put(f"{ITEMS}{document.item_id}/page-offset", json={"offset": offset})
    assert response.status_code == 204, response.text


async def pdf(client: AsyncClient, kb_dir: Path, title: str, offset: int | None = None, pages: int = 50) -> Stored:
    """有頁資料的掃描 PDF(沒有元件,頁停在待辨識);`offset` 走端點設成手動位移。"""
    stored = await add_pdf(kb_dir, scanned_pdf(pages), title)
    if offset is not None:
        await set_offset(client, stored, offset)
    return stored


def marks(body: dict[str, Any]) -> list[tuple[int, int, int, int]]:
    """(秒, 印刷頁碼, PDF 頁, 哪一份)。"""
    return [
        (m["start_ms"] // 1000, m["printed_page"], m["pdf_page"], m["document_id"]) for m in body["marks"]
    ]


def by_second(body: dict[str, Any], second: int) -> dict[str, Any]:
    found = [m for m in body["marks"] if m["start_ms"] == second * 1000]
    assert len(found) == 1, found
    return dict(found[0])


def tree_hashes(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }
