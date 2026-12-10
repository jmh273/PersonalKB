"""設定的讀寫:金鑰、模型、單價表(design D7、D14)。services 不碰 HTTP;錯誤用 library 的 InvalidInputError。

app_settings 的鍵:gemini_api_key(`{"dpapi": base64}`)、text_model、embedding_model、prices、kb_dir。
金鑰的明文只在 `resolve_key` 回傳給閘道,畫面與 API 回應只有狀態與末四碼。
"""

import asyncio
import json
import math
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_config
from app.db_snapshots import snapshot_source_path
from app.llm import secrets
from app.llm.pricing import (
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_PRICES,
    DEFAULT_TEXT_MODEL,
    PriceRow,
)
from app.models import AppSetting, Category, Item
from app.services.library import kb_files, kb_location
from app.services.library.errors import ConflictError, InvalidInputError
from app.services.library.kb_location import KbLocationError, KbSource
from app.services.library.locks import kb_lock

KEY_SETTING = "gemini_api_key"
TEXT_MODEL_SETTING = "text_model"
EMBEDDING_MODEL_SETTING = "embedding_model"
PRICES_SETTING = "prices"
KB_DIR_SETTING = "kb_dir"
MIN_API_KEY_LENGTH = 20

KeyState = Literal["unset", "set", "unreadable"]


async def get_json(db: AsyncSession, key: str) -> Any | None:
    row = await db.get(AppSetting, key)
    if row is None:
        return None
    try:
        return json.loads(row.value)
    except ValueError:
        return None


async def put_json(db: AsyncSession, key: str, value: Any) -> None:
    """寫入(不提交):呼叫端自己提交,讓多個鍵能在同一個交易內改。"""
    text = json.dumps(value, ensure_ascii=False)
    row = await db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=text))
    else:
        row.value = text


async def delete_key_row(db: AsyncSession, key: str) -> None:
    row = await db.get(AppSetting, key)
    if row is not None:
        await db.delete(row)


# --- 金鑰 ---


@dataclass(frozen=True)
class KeyStatus:
    state: KeyState
    last4: str | None


async def resolve_key(db: AsyncSession) -> tuple[KeyStatus, str | None]:
    """(狀態, 金鑰明文)。明文只有 state == 'set' 時才有;只給閘道用。"""
    stored = await get_json(db, KEY_SETTING)
    if stored is None:
        return KeyStatus("unset", None), None
    try:
        key = secrets.unprotect_key(stored)
    except secrets.KeyUnreadableError:
        return KeyStatus("unreadable", None), None
    return KeyStatus("set", key[-4:]), key


async def key_status(db: AsyncSession) -> KeyStatus:
    return (await resolve_key(db))[0]


async def save_key(db: AsyncSession, raw: str) -> KeyStatus:
    key = raw.strip()
    if len(key) < MIN_API_KEY_LENGTH:
        raise InvalidInputError(f"金鑰長度不足:至少需要 {MIN_API_KEY_LENGTH} 個字元")
    try:
        stored = secrets.protect_key(key)
    except secrets.KeyUnsupportedError as exc:
        raise InvalidInputError(str(exc)) from exc
    except OSError as exc:
        raise InvalidInputError("無法加密保存金鑰,請再試一次") from exc
    await put_json(db, KEY_SETTING, stored)
    await db.commit()
    return KeyStatus("set", key[-4:])


async def delete_key(db: AsyncSession) -> None:
    await delete_key_row(db, KEY_SETTING)
    await db.commit()


# --- 模型與單價 ---


@dataclass(frozen=True)
class ModelSettings:
    text_model: str
    embedding_model: str
    prices: list[PriceRow]

    def price_of(self, model: str) -> PriceRow | None:
        for row in self.prices:
            if row.model == model:
                return row
        return None


def _stored_prices(raw: Any) -> list[PriceRow] | None:
    if not isinstance(raw, list):
        return None
    rows: list[PriceRow] = []
    for entry in raw:
        if not isinstance(entry, dict):
            return None
        rows.append(
            PriceRow(
                str(entry.get("model", "")),
                entry.get("input"),
                entry.get("output"),
                str(entry.get("checked_on", "")),
            )
        )
    return rows


async def get_models(db: AsyncSession) -> ModelSettings:
    text_model = await get_json(db, TEXT_MODEL_SETTING)
    embedding_model = await get_json(db, EMBEDDING_MODEL_SETTING)
    prices = _stored_prices(await get_json(db, PRICES_SETTING))
    return ModelSettings(
        text_model=text_model if isinstance(text_model, str) and text_model else DEFAULT_TEXT_MODEL,
        embedding_model=(
            embedding_model
            if isinstance(embedding_model, str) and embedding_model
            else DEFAULT_EMBEDDING_MODEL
        ),
        prices=list(DEFAULT_PRICES) if prices is None else prices,
    )


def _clean_model_name(raw: str, label: str) -> str:
    name = raw.strip()
    if not name:
        raise InvalidInputError(f"{label}不可為空")
    return name


def _price_number(value: object, row_no: int, column: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value < 0:
        raise InvalidInputError(f"單價表第 {row_no} 列的{column}必須是非負的數字(或留空)")
    return float(value)


def validate_prices(rows: list[dict[str, Any]]) -> list[PriceRow]:
    """驗證整份單價表;錯誤訊息指出哪一列哪一欄(列號從 1 起)。"""
    cleaned: list[PriceRow] = []
    seen: set[str] = set()
    for number, row in enumerate(rows, start=1):
        model = str(row.get("model", "")).strip()
        if not model:
            raise InvalidInputError(f"單價表第 {number} 列的模型名稱不可為空")
        if model in seen:
            raise InvalidInputError(f"單價表第 {number} 列的模型名稱「{model}」重複")
        seen.add(model)
        price_in = _price_number(row.get("input"), number, "輸入單價")
        price_out = _price_number(row.get("output"), number, "輸出單價")
        checked_on = str(row.get("checked_on", "")).strip()
        try:
            date.fromisoformat(checked_on)
        except ValueError as exc:
            raise InvalidInputError(f"單價表第 {number} 列的查價日期必須是有效日期(YYYY-MM-DD)") from exc
        cleaned.append(PriceRow(model, price_in, price_out, checked_on))
    return cleaned


async def update_models(
    db: AsyncSession,
    *,
    text_model: str | None = None,
    embedding_model: str | None = None,
    prices: list[dict[str, Any]] | None = None,
) -> ModelSettings:
    """整批驗證通過才寫入(任一欄無效就一欄都不改)。"""
    new_text = _clean_model_name(text_model, "問答模型") if text_model is not None else None
    new_embedding = (
        _clean_model_name(embedding_model, "嵌入模型") if embedding_model is not None else None
    )
    new_prices = validate_prices(prices) if prices is not None else None
    if new_text is not None:
        await put_json(db, TEXT_MODEL_SETTING, new_text)
    if new_embedding is not None:
        await put_json(db, EMBEDDING_MODEL_SETTING, new_embedding)
    if new_prices is not None:
        await put_json(
            db,
            PRICES_SETTING,
            [
                {"model": p.model, "input": p.input, "output": p.output, "checked_on": p.checked_on}
                for p in new_prices
            ],
        )
    await db.commit()
    return await get_models(db)


# --- 知識庫位置(design D12) ---


@dataclass(frozen=True)
class KbDirInfo:
    path: str
    source: KbSource
    item_count: int


async def item_count(db: AsyncSession) -> int:
    return int((await db.execute(select(func.count(Item.id)))).scalar_one())


async def kb_dir_info(db: AsyncSession) -> KbDirInfo:
    return KbDirInfo(str(kb_location.kb_root()), kb_location.kb_source(), await item_count(db))


def load_kb_dir_override() -> None:
    """啟動時(migration 之後)把設定頁存的知識庫位置載入行程內覆寫值。

    用同步 sqlite3 讀:啟動流程在 uvicorn 開事件迴圈之前,不能先用非同步引擎(連線會綁到別的迴圈)。
    讀不到(沒有資料庫、沒有這個鍵、值壞掉)就不設覆寫。
    """
    db_path = snapshot_source_path(app_config.DATABASE_URL)
    if db_path is None or not db_path.exists():
        return
    with closing(sqlite3.connect(str(db_path))) as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (KB_DIR_SETTING,)).fetchone()
    if row is None:
        return
    try:
        value = json.loads(row[0])
    except ValueError:
        return
    if isinstance(value, str) and Path(value).is_absolute():
        kb_location.set_override(value)


async def change_kb_dir(db: AsyncSession, raw_path: str) -> KbDirInfo:
    """沒有任何項目時把知識庫位置改成另一個完整路徑,並在新位置為既有分類建立資料夾。

    舊位置的空分類資料夾與 `.index` 不刪(避免刪錯使用者的資料夾)。拿階段 2 的知識庫變更鎖。
    """
    path = raw_path.strip()
    if not path or not Path(path).is_absolute():
        raise InvalidInputError(f"知識庫位置必須是完整路徑,目前輸入為「{path}」")
    async with kb_lock():
        count = await item_count(db)
        if count > 0:
            raise ConflictError(f"已有 {count} 筆資料,目前不支援搬移整個知識庫")
        try:
            current: Path | None = kb_location.kb_root()
        except KbLocationError:
            current = None  # 現有設定本身無效時,允許用新的覆蓋它
        if (
            current is not None
            and not _same_path(path, current)
            and (kb_location.is_inside(path, current) or kb_location.is_inside(current, path))
        ):
            raise InvalidInputError("新的知識庫位置不可以是現有位置的上層或下層資料夾")
        previous = kb_location.get_override()
        kb_location.set_override(path)
        try:
            names = [c.name for c in (await db.execute(select(Category))).scalars()]
            for name in names:
                await asyncio.to_thread(kb_files.create_category_dir, name)
            await put_json(db, KB_DIR_SETTING, path)
            await db.commit()
        except BaseException:
            await db.rollback()
            kb_location.set_override(previous)
            raise
    return await kb_dir_info(db)


def _same_path(path: str, other: Path) -> bool:
    return kb_location.is_inside(path, other) and kb_location.is_inside(other, path)
