"""🔴 `.index` 向量檔的唯一寫檔模組(design D4、D5、D13)。

位置:`<kb_root>\\.index\\vectors\\vectors.npy`(每段一列、float16)與 `vectors.json`(說明檔:模型、維度、
每一列對應的段落 id 與嵌入文字的 SHA-256)。`.index` 不會與分類資料夾撞名:階段 2 的分類名稱規則拒絕它。

- 載入 `load()` 結果三選一:`Missing`(缺檔)、`Stale`(說明檔壞掉、格式不認得、形狀與列數或維度不符)、`VectorSet`。
  缺檔與不一致分開說明,互不為子類別(照 ReplyMocs)。
- 寫入 `write_replace()`:先寫 `vectors.staging-<8 碼>\\`(寫完 flush + fsync),以載入端同一套檢查驗證,
  通過才把現有 `vectors\\` 改名成 `vectors.prev-<8 碼>\\`、暫存換成 `vectors\\`;任何一步失敗現有檔案維持原狀。
- 回復 `recover()`:`vectors\\` 不存在而有 `vectors.prev-*` → 把最新的改回;另刪殘留的暫存資料夾。
- 每個寫入原語進場先確認目的地在 `kb_root()/.index` 之內,不在就丟錯、不寫。掃描式守門
  `tests/unit/test_kb_write_gate.py` 把這個檔列為白名單(理由:`.index` 的唯一寫入點)。
"""

import json
import os
import shutil
import tempfile
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

import numpy as np
import numpy.typing as npt

from app.services.library.kb_location import is_inside, kb_root

INDEX_DIR_NAME = ".index"
VECTORS_DIR_NAME = "vectors"
NPY_NAME = "vectors.npy"
JSON_NAME = "vectors.json"
STAGING_PREFIX = "vectors.staging-"
PREV_PREFIX = "vectors.prev-"
FORMAT = 1
VECTOR_DTYPE = np.float16


class VectorStoreError(Exception):
    """向量檔的寫入或驗證失敗;訊息是給使用者看的原因。"""


class OutsideIndexError(VectorStoreError):
    """寫入目的地不在 `kb_root()/.index` 內。"""


@dataclass(frozen=True)
class VectorRow:
    segment_id: int
    sha256: str


@dataclass(frozen=True)
class VectorSet:
    model: str
    dims: int
    rows: list[VectorRow]
    matrix: npt.NDArray[np.float16]


@dataclass(frozen=True)
class Missing:
    files: list[str]


@dataclass(frozen=True)
class Stale:
    reason: str


LoadResult = VectorSet | Missing | Stale

_write_count = 0


def write_generation() -> int:
    """行程內的向量檔寫入次數,記憶體快取以它當版本(design D4)。"""
    return _write_count


def index_dir() -> Path:
    return kb_root() / INDEX_DIR_NAME


def vectors_dir() -> Path:
    return index_dir() / VECTORS_DIR_NAME


def _require_inside(path: Path) -> None:
    if not is_inside(path, index_dir()):
        raise OutsideIndexError(f"拒絕寫入索引資料夾以外的路徑:{path}")


def _reason(exc: OSError) -> str:
    return exc.strerror or str(exc)


# --- 載入 ---


def load(directory: Path | None = None) -> LoadResult:
    folder = vectors_dir() if directory is None else directory
    missing = [name for name in (NPY_NAME, JSON_NAME) if not (folder / name).is_file()]
    if missing:
        return Missing(missing)
    try:
        meta = json.loads((folder / JSON_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Stale("說明檔 vectors.json 無法解析")
    parsed = _parse_meta(meta)
    if isinstance(parsed, Stale):
        return parsed
    model, dims, rows = parsed
    try:
        matrix = np.load(folder / NPY_NAME, allow_pickle=False)
    except (OSError, ValueError, EOFError):
        return Stale("向量檔 vectors.npy 無法讀取")
    if matrix.dtype != VECTOR_DTYPE:
        return Stale(f"向量檔的資料型別是 {matrix.dtype},預期 float16")
    if matrix.ndim != 2 or matrix.shape != (len(rows), dims):
        return Stale(f"向量檔形狀 {tuple(matrix.shape)} 與說明檔不符(預期 ({len(rows)}, {dims}))")
    return VectorSet(model=model, dims=dims, rows=rows, matrix=matrix)


def _parse_meta(meta: object) -> tuple[str, int, list[VectorRow]] | Stale:
    if not isinstance(meta, dict) or meta.get("format") != FORMAT:
        return Stale("說明檔的格式版本不認得")
    model, dims, raw_rows = meta.get("model"), meta.get("dims"), meta.get("rows")
    if not isinstance(model, str) or not isinstance(dims, int) or isinstance(dims, bool):
        return Stale("說明檔缺少模型或維度")
    if not isinstance(raw_rows, list):
        return Stale("說明檔的 rows 不是清單")
    rows: list[VectorRow] = []
    for entry in raw_rows:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("segment_id"), int)
            or not isinstance(entry.get("sha256"), str)
        ):
            return Stale("說明檔的 rows 內容不正確")
        rows.append(VectorRow(int(entry["segment_id"]), str(entry["sha256"])))
    return model, dims, rows


# --- 寫入 ---


def _write_file(path: Path, mode: str, writer: Callable[[IO[Any]], object]) -> None:
    _require_inside(path)
    with open(path, mode) as handle:
        writer(handle)
        handle.flush()
        os.fsync(handle.fileno())


def _remove_tree(path: Path) -> None:
    _require_inside(path)
    shutil.rmtree(path, ignore_errors=True)


def write_replace(
    rows: Sequence[VectorRow],
    matrix: npt.NDArray[np.floating[Any]],
    model: str,
    dims: int,
) -> None:
    """先落暫存、驗證通過才換名。失敗丟 VectorStoreError,現有的向量檔與說明檔維持原狀。"""
    global _write_count
    if matrix.shape != (len(rows), dims):
        raise VectorStoreError(f"向量形狀 {tuple(matrix.shape)} 與 {len(rows)} 列、{dims} 維不符")
    target = vectors_dir()
    suffix = uuid.uuid4().hex[:8]
    staging = target.parent / f"{STAGING_PREFIX}{suffix}"
    prev = target.parent / f"{PREV_PREFIX}{suffix}"
    _require_inside(target)
    _require_inside(staging)
    _require_inside(prev)
    meta = {
        "format": FORMAT,
        "model": model,
        "dims": dims,
        "rows": [{"segment_id": r.segment_id, "sha256": r.sha256} for r in rows],
    }
    try:
        os.makedirs(staging)
        _write_file(staging / NPY_NAME, "wb", lambda fh: np.save(fh, matrix.astype(VECTOR_DTYPE)))
        _write_file(
            staging / JSON_NAME,
            "wb",
            lambda fh: fh.write(json.dumps(meta, ensure_ascii=False).encode("utf-8")),
        )
        loaded = load(staging)
        if not isinstance(loaded, VectorSet) or loaded.model != model or loaded.dims != dims:
            raise VectorStoreError("暫存的向量檔驗證失敗,沒有取代現有檔案")
        if len(loaded.rows) != len(rows):
            raise VectorStoreError("暫存的向量檔列數不符,沒有取代現有檔案")
        _swap_in(staging, target, prev)
    except OSError as exc:
        _remove_tree(staging)
        raise VectorStoreError(f"寫入向量檔失敗:{_reason(exc)}") from exc
    except BaseException:
        _remove_tree(staging)
        raise
    _write_count += 1
    _remove_tree(prev)
    _clean_leftovers(target.parent)


def _swap_in(staging: Path, target: Path, prev: Path) -> None:
    had_current = target.exists()
    if had_current:
        os.replace(target, prev)
    try:
        os.replace(staging, target)
    except OSError:
        if had_current:
            os.replace(prev, target)  # 第二步失敗:把舊的改回
        raise


def _clean_leftovers(folder: Path) -> None:
    """刪殘留的暫存資料夾;刪不掉只略過(下次啟動回復或寫入時再清)。"""
    if not folder.is_dir():
        return
    for entry in folder.iterdir():
        if entry.name.startswith(STAGING_PREFIX):
            _remove_tree(entry)


# --- 回復 ---


def recover() -> list[str]:
    """啟動回復:`vectors\\` 不存在而有 `vectors.prev-*` → 把最新的改回;刪殘留的暫存與多餘的 prev。

    回傳無法處理的說明(空 = 全部完成)。
    """
    global _write_count
    folder = index_dir()
    if not folder.is_dir():
        return []
    problems: list[str] = []
    target = vectors_dir()
    prevs = sorted(
        (e for e in folder.iterdir() if e.name.startswith(PREV_PREFIX) and e.is_dir()),
        key=lambda e: e.stat().st_mtime_ns,
        reverse=True,
    )
    if not target.exists() and prevs:
        try:
            os.replace(prevs[0], target)
            prevs = prevs[1:]
            _write_count += 1
        except OSError as exc:
            problems.append(f"無法回復向量資料夾:{_reason(exc)}")
    if target.exists():
        for old in prevs:
            _remove_tree(old)
    _clean_leftovers(folder)
    return problems


# --- 打包版自測用 ---


def float16_roundtrip_check() -> None:
    """float16 矩陣 `np.save`/`np.load` 來回(暫存目錄,不碰知識庫與資料庫);不一致就丟 AssertionError。"""
    original = np.array([[0.5, -1.25, 3.0], [0.0, 2.0, -0.125]], dtype=VECTOR_DTYPE)
    with tempfile.TemporaryDirectory(prefix="pkb-selftest-") as tmp:
        path = Path(tmp) / "check.npy"
        with open(path, "wb") as handle:
            np.save(handle, original)
        restored = np.load(path, allow_pickle=False)
    if restored.dtype != VECTOR_DTYPE or not np.array_equal(restored, original):
        raise AssertionError("float16 向量存取來回的結果不一致")

