"""文件匯入測試的共用小工具:產生 docx 位元組、走 API 掃描與匯入、讀資料庫。"""

import hashlib
import io
import os
from pathlib import Path

from docx import Document
from httpx import AsyncClient
from sqlalchemy import select

from app.database import async_session_factory
from app.models import ItemFile

SCAN = "/api/v1/imports/documents/scan"
IMPORT = "/api/v1/imports/documents/"
ITEMS = "/api/v1/items/"
STAMP_NS = 1_700_000_000_000_000_000  # 固定的來源修改時間(奈秒)

LONG_TEXT = "Budget review on Wednesday"


def docx_bytes(paragraphs: list[str], heading: str | None = None) -> bytes:
    document = Document()
    if heading is not None:
        document.add_heading(heading, 1)
    for text in paragraphs:
        document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def write_doc(folder: Path, name: str, data: bytes, *, stamp: bool = True) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(data)
    if stamp:
        os.utime(path, ns=(STAMP_NS, STAMP_NS))
    return path


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def scan_docs(client: AsyncClient, path: Path | str) -> dict[str, dict[str, object]]:
    response = await client.post(SCAN, json={"paths": [str(path)]})
    assert response.status_code == 200, response.text
    return {row["name"]: row for row in response.json()["files"]}


async def import_docs(
    client: AsyncClient, folder: Path, names: list[str], category_id: int
) -> list[dict[str, object]]:
    response = await client.post(
        IMPORT, json={"source_dir": str(folder), "names": names, "category_id": category_id}
    )
    assert response.status_code == 200, response.text
    return list(response.json())


async def import_doc(client: AsyncClient, folder: Path, name: str, category_id: int) -> int:
    """匯入一個檔,回傳 item id(失敗就讓測試當場失敗)。"""
    result = (await import_docs(client, folder, [name], category_id))[0]
    assert result["error"] is None, result
    return int(str(result["item_id"]))


async def stored_files(item_id: int) -> dict[str, tuple[int, str]]:
    async with async_session_factory() as session:
        rows = await session.execute(select(ItemFile).where(ItemFile.item_id == item_id))
        return {row.role: (row.size_bytes, row.sha256) for row in rows.scalars()}


def leftovers(folder: Path) -> list[str]:
    """資料夾內的暫存檔(.pkb-tmp / .pkb-bak / .pkb-del)。"""
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if p.name.endswith((".pkb-tmp", ".pkb-bak", ".pkb-del")))
