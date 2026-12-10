from pathlib import Path

from httpx import AsyncClient

from tests.unit.vt_fixture import import_prefix, make_group, new_category

# 1000 位元組:0..255 重複 3 次(768)再補 232 個 0
FAKE_MP3 = bytes(range(256)) * 3 + bytes(232)


async def _item_with_fake_mp3(client: AsyncClient, tmp_path: Path, tag: str) -> int:
    src = tmp_path / "src"
    make_group(src, f"{tag}-錄音", mp3=FAKE_MP3)
    category_id = await new_category(client, f"{tag}-會議")
    return await import_prefix(client, src, f"{tag}-錄音", category_id)


async def test_range_request_gets_206_with_the_exact_slice(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    assert len(FAKE_MP3) == 1000
    item_id = await _item_with_fake_mp3(client, tmp_path, "rg1")
    response = await client.get(f"/api/v1/items/{item_id}/audio", headers={"Range": "bytes=0-99"})
    assert response.status_code == 206
    assert response.headers["content-range"] == "bytes 0-99/1000"
    assert response.content == bytes(range(100))
    assert response.headers["content-type"].startswith("audio/mpeg")


async def test_request_without_range_gets_the_whole_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    item_id = await _item_with_fake_mp3(client, tmp_path, "rg2")
    response = await client.get(f"/api/v1/items/{item_id}/audio")
    assert response.status_code == 200
    assert len(response.content) == 1000
    assert response.content == FAKE_MP3


async def test_audio_removed_from_the_knowledge_base_is_404_naming_the_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    item_id = await _item_with_fake_mp3(client, tmp_path, "rg3")
    (kb_dir / "rg3-會議" / "rg3-錄音.audio.mp3").unlink()
    response = await client.get(f"/api/v1/items/{item_id}/audio")
    assert response.status_code == 404
    assert "rg3-錄音.audio.mp3" in response.json()["detail"]


async def test_audio_of_an_unknown_item_is_404(client: AsyncClient, kb_dir: Path) -> None:
    assert (await client.get("/api/v1/items/999999/audio")).status_code == 404
