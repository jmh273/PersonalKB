"""辨識相關測試的共用夾具:知識庫裡放一份 PDF(可帶頁資料),以及自編文字的混合型 PDF。"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from app.database import async_session_factory
from app.models import Category, DocPage, Item, ItemFile, PdfDocument
from app.services.documents.recognition import plan
from tests.unit.scan_fixture import ImagePage, TextPage, build_pdf, dots_image

TEXT_1 = TextPage(("第一頁第一行預算審查會議紀錄", "第一頁第二行預算審查會議紀錄"))
TEXT_2 = TextPage(("第二頁第一行預算審查會議紀錄", "第二頁第二行預算審查會議紀錄"))
TEXT_4 = TextPage(("第四頁第一行預算審查會議紀錄", "第四頁第二行預算審查會議紀錄"))


def scan_page(label: str = "scan") -> ImagePage:
    return ImagePage(dots_image([label]))


def mixed_pdf() -> bytes:
    """第 1、2、4 頁有文字層(各兩行),第 3、5 頁是掃描圖。"""
    return build_pdf([TEXT_1, TEXT_2, scan_page("three"), TEXT_4, scan_page("five")])


def scanned_pdf(pages: int) -> bytes:
    return build_pdf([scan_page(f"page {n}") for n in range(1, pages + 1)])


@dataclass(frozen=True)
class Stored:
    item_id: int
    path: Path
    data: bytes


async def add_pdf(kb_dir: Path, data: bytes, title: str = "講義", *, planned: bool = True) -> Stored:
    """知識庫放一個 PDF 與它的項目;`planned` 時照 `plan_pages` 建頁資料(同匯入)。"""
    sha = hashlib.sha256(data).hexdigest()
    async with async_session_factory() as db:
        category = Category(name=f"辨識-{title}", name_key=f"辨識-{title}")
        db.add(category)
        await db.flush()
        item = Item(kind="document", category_id=category.id, title=title, title_key=title)
        item.files.append(ItemFile(role="original_pdf", size_bytes=len(data), sha256=sha))
        db.add(item)
        await db.flush()
        if planned:
            await plan.apply_plan(db, item.id, sha, await plan.plan_pages(data))
        await db.commit()
        item_id = item.id
    path = kb_dir / f"辨識-{title}" / f"{title}.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return Stored(item_id, path, data)


async def rows(item_id: int) -> list[DocPage]:
    async with async_session_factory() as db:
        from app.services.documents.recognition import store

        return await store.pages(db, item_id)


async def document(item_id: int) -> PdfDocument:
    async with async_session_factory() as db:
        found = await db.get(PdfDocument, item_id)
    assert found is not None
    return found


async def set_page(item_id: int, pdf_page: int, **values: object) -> None:
    """直接改一頁的欄位並重算雜湊(模擬辨識或修正已經寫入)。"""
    from app.services.documents.recognition import store

    async with async_session_factory() as db:
        row = await store.page(db, item_id, pdf_page)
        assert row is not None
        for key, value in values.items():
            setattr(row, key, value)
        await store.refresh_hash(db, item_id)
        await db.commit()
