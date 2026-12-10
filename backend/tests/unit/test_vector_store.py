"""向量檔的保管:載入三選一、先落暫存再換名、回復、目的地限制(design D5)。"""

import hashlib
import os
from pathlib import Path

import numpy as np
import pytest

from app.services.index import vector_store
from app.services.index.vector_store import (
    Missing,
    OutsideIndexError,
    Stale,
    VectorRow,
    VectorSet,
    VectorStoreError,
)

DIMS = 768
MODEL = "gemini-embedding-2"


def make_rows(count: int) -> list[VectorRow]:
    return [VectorRow(10 + i, hashlib.sha256(str(i).encode()).hexdigest()) for i in range(count)]


def make_matrix(count: int, seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).standard_normal((count, DIMS)).astype(np.float32)


def snapshot(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


def write_three(kb_dir: Path) -> Path:
    vector_store.write_replace(make_rows(3), make_matrix(3), MODEL, DIMS)
    return kb_dir / ".index" / "vectors"


def test_write_then_load_roundtrip(kb_dir: Path) -> None:
    write_three(kb_dir)
    loaded = vector_store.load()
    assert isinstance(loaded, VectorSet)
    assert loaded.rows == make_rows(3)
    assert (loaded.model, loaded.dims) == (MODEL, DIMS)
    assert loaded.matrix.dtype == np.float16
    assert loaded.matrix.shape == (3, DIMS)
    assert np.array_equal(loaded.matrix, make_matrix(3).astype(np.float16))


def test_missing_npy_is_reported_by_name_not_as_stale(kb_dir: Path) -> None:
    folder = write_three(kb_dir)
    (folder / "vectors.npy").unlink()
    assert vector_store.load() == Missing(["vectors.npy"])


def test_no_index_folder_at_all_is_missing_both_files(kb_dir: Path) -> None:
    assert vector_store.load() == Missing(["vectors.npy", "vectors.json"])


def test_more_rows_than_matrix_lines_is_stale(kb_dir: Path) -> None:
    folder = write_three(kb_dir)
    meta = (folder / "vectors.json").read_text(encoding="utf-8")
    extra = '{"segment_id": 99, "sha256": "x"}'
    (folder / "vectors.json").write_text(meta.replace('"rows": [', '"rows": [' + extra + ", "), encoding="utf-8")
    loaded = vector_store.load()
    assert isinstance(loaded, Stale)
    assert "形狀" in loaded.reason


def test_matrix_dims_different_from_the_metadata_dims_is_stale(kb_dir: Path) -> None:
    folder = write_three(kb_dir)  # 說明檔 dims = 768
    narrow = np.load(folder / "vectors.npy")[:, :512]  # 列數相同、只有維度不符
    np.save(folder / "vectors.npy", narrow)
    loaded = vector_store.load()
    assert isinstance(loaded, Stale)
    assert "形狀" in loaded.reason and "768" in loaded.reason


def test_garbage_metadata_is_stale(kb_dir: Path) -> None:
    folder = write_three(kb_dir)
    (folder / "vectors.json").write_text("not json", encoding="utf-8")
    assert isinstance(vector_store.load(), Stale)


def test_failed_np_save_leaves_the_old_files_byte_identical(
    kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = write_three(kb_dir)
    before = snapshot(folder)

    def boom(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(np, "save", boom)
    with pytest.raises(VectorStoreError, match="寫入向量檔失敗"):
        vector_store.write_replace(make_rows(4), make_matrix(4, seed=1), MODEL, DIMS)
    assert snapshot(folder) == before
    assert list((kb_dir / ".index").glob("vectors.staging-*")) == []


def test_failed_verification_leaves_the_old_files_alone(
    kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = write_three(kb_dir)
    before = snapshot(folder)
    monkeypatch.setattr(vector_store, "load", lambda directory=None: Stale("壞了"))
    with pytest.raises(VectorStoreError, match="驗證失敗"):
        vector_store.write_replace(make_rows(4), make_matrix(4, seed=1), MODEL, DIMS)
    assert snapshot(folder) == before
    assert list((kb_dir / ".index").glob("vectors.staging-*")) == []


def test_failed_swap_puts_the_old_folder_back(kb_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = write_three(kb_dir)
    before = snapshot(folder)
    real_replace = os.replace
    calls: list[int] = []

    def flaky(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        calls.append(1)
        if len(calls) == 2:  # 第一次:舊的 → prev;第二次:暫存 → vectors(失敗)
            raise OSError("locked")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky)  # vector_store 用的是同一個 os 模組
    with pytest.raises(VectorStoreError):
        vector_store.write_replace(make_rows(4), make_matrix(4, seed=1), MODEL, DIMS)
    monkeypatch.undo()
    assert snapshot(folder) == before
    assert list((kb_dir / ".index").glob("vectors.prev-*")) == []


def test_successful_replace_cleans_up_and_counts_the_write(kb_dir: Path) -> None:
    write_three(kb_dir)
    generation = vector_store.write_generation()
    vector_store.write_replace(make_rows(2), make_matrix(2, seed=2), MODEL, DIMS)
    assert vector_store.write_generation() == generation + 1
    assert sorted(p.name for p in (kb_dir / ".index").iterdir()) == ["vectors"]
    loaded = vector_store.load()
    assert isinstance(loaded, VectorSet) and len(loaded.rows) == 2


def test_recover_brings_back_a_folder_moved_aside(kb_dir: Path) -> None:
    folder = write_three(kb_dir)
    folder.rename(folder.parent / "vectors.prev-abc")  # 換名途中結束:舊的已移開、新的尚未換上
    assert isinstance(vector_store.load(), Missing)
    assert vector_store.recover() == []
    assert isinstance(vector_store.load(), VectorSet)


def test_recover_removes_leftover_staging(kb_dir: Path) -> None:
    write_three(kb_dir)
    leftover = kb_dir / ".index" / "vectors.staging-x"
    leftover.mkdir()
    (leftover / "vectors.npy").write_bytes(b"half")
    vector_store.recover()
    assert not leftover.exists()
    assert isinstance(vector_store.load(), VectorSet)


def test_recover_prefers_the_newest_prev_and_drops_the_rest(kb_dir: Path) -> None:
    folder = write_three(kb_dir)
    older = folder.parent / "vectors.prev-old"
    newer = folder.parent / "vectors.prev-new"
    folder.rename(older)
    older.joinpath("marker").write_text("old")
    newer.mkdir()
    newer.joinpath("marker").write_text("new")
    os.utime(older, ns=(1_000_000_000, 1_000_000_000))
    os.utime(newer, ns=(2_000_000_000, 2_000_000_000))
    vector_store.recover()
    assert (folder / "marker").read_text() == "new"
    assert not older.exists()


def test_recover_without_an_index_folder_does_nothing(kb_dir: Path) -> None:
    assert vector_store.recover() == []
    assert not (kb_dir / ".index").exists()


def test_destination_outside_the_index_folder_is_refused(
    kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "outside"
    monkeypatch.setattr(vector_store, "vectors_dir", lambda: outside / "vectors")
    with pytest.raises(OutsideIndexError):
        vector_store.write_replace(make_rows(1), make_matrix(1), MODEL, DIMS)
    assert not outside.exists()


def test_shape_mismatch_is_refused_before_touching_disk(kb_dir: Path) -> None:
    with pytest.raises(VectorStoreError, match="不符"):
        vector_store.write_replace(make_rows(3), make_matrix(2), MODEL, DIMS)
    assert not (kb_dir / ".index").exists()


def test_float16_roundtrip_check_passes() -> None:
    vector_store.float16_roundtrip_check()
