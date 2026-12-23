"""啟動與結束測試用的子行程(pdf-ocr D7):以假的 OCR 元件執行真的 `__main__.serve()`。

- `seed`:升級資料庫,放兩份掃描 PDF:第一份兩頁(第 1 頁停在 rendering、抽取規則版本是舊的),
  第二份一頁、什麼都是現行的(只有「續做」會把它排進去)。
- `serve <行為> <紀錄檔>`:元件視為已安裝,指令換成 `fake_component.py`。
"""

import asyncio
import importlib.util
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))


def seed() -> None:
    from app.config import settings
    from app.database import async_session_factory
    from app.db_migrations import upgrade_database
    from tests.fakes.fake_ocr import fake_pdf
    from tests.unit.recognition_helpers import add_pdf, set_page

    upgrade_database()

    async def add() -> None:
        from app.models import PdfDocument

        stored = await add_pdf(Path(settings.KB_DIR), fake_pdf(2))
        await set_page(stored.item_id, 1, status="rendering")
        async with async_session_factory() as db:
            found = await db.get(PdfDocument, stored.item_id)
            assert found is not None
            found.plan_rule = "舊規則"
            await db.commit()
        await add_pdf(Path(settings.KB_DIR), fake_pdf(1), "乙")

    asyncio.run(add())


def serve(behavior: str, log: str) -> int:
    from app.services.components import component_files, status
    from app.services.ocr import service

    folder = Path(log).parent
    status.detect = lambda: status.ComponentStatus("installed", 1)
    component_files.install_dir = lambda: folder
    fake = str(BACKEND / "tests" / "fakes" / "fake_component.py")
    service.command_for = lambda folder: [sys.executable, fake, behavior, "--log", log]
    spec = importlib.util.spec_from_file_location("entrypoint", BACKEND / "__main__.py")
    assert spec is not None and spec.loader is not None
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    return int(entry.serve())


if __name__ == "__main__":
    if sys.argv[1] == "seed":
        seed()
    else:
        sys.exit(serve(sys.argv[2], sys.argv[3]))
