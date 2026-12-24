"""選擇視窗端點(import-source-picker D4)。全部用假對話框。"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from fastapi.routing import iter_route_contexts
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.main import app
from app.routers import source_picker as router
from app.services.source_picker import dialog
from tests.unit.source_picker_helpers import FakeDialog

URL = "/api/v1/source-picker/"
BODY = {"kind": "documents", "mode": "files", "initial": "D:\\資料"}
FAILED = "選擇視窗打不開,請改用輸入路徑"
BUSY = "選擇視窗已經開著,請先在那個視窗選擇或取消"


@pytest.fixture(autouse=True)
def windows_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(router, "PLATFORM", "win32")


@asynccontextmanager
async def _from_ip(ip: str) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app, client=(ip, 50000))
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as c:
        yield c


async def _put(client: AsyncClient, fake: FakeDialog, paths: list[str] | None) -> tuple[int, object]:
    fake.opened.clear()
    task = asyncio.create_task(client.put(URL, json=BODY))
    assert await asyncio.to_thread(fake.opened.wait, 3), "假對話框沒有被開啟"
    fake.choose(paths)
    response = await asyncio.wait_for(task, 3)
    return response.status_code, response.json()


async def test_get_reports_available_without_opening(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDialog(monkeypatch)
    response = await client.get(URL)
    assert (response.status_code, response.json()) == (200, {"available": True, "reason": None})
    assert fake.specs == []


async def test_get_reports_server(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "MODE", "server")
    assert (await client.get(URL)).json() == {"available": False, "reason": "server"}


async def test_get_reports_unsupported(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(router, "PLATFORM", "linux")
    assert (await client.get(URL)).json() == {"available": False, "reason": "unsupported"}


async def test_get_reports_remote() -> None:
    async with _from_ip("192.168.1.9") as remote:
        assert (await remote.get(URL)).json() == {"available": False, "reason": "remote"}


async def test_put_returns_the_paths_and_passes_the_request_on(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDialog(monkeypatch)
    assert await _put(client, fake, ["D:\\資料\\a.pdf", "D:\\資料\\b.docx"]) == (
        200,
        {"paths": ["D:\\資料\\a.pdf", "D:\\資料\\b.docx"]},
    )
    assert fake.specs == [dialog.DialogSpec("documents", "files", "D:\\資料")]


async def test_put_cancel_is_an_empty_list(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDialog(monkeypatch)
    assert await _put(client, fake, None) == (200, {"paths": []})


@pytest.mark.parametrize("why", ["server", "platform", "remote", "rebinding"])
async def test_put_is_refused_without_opening_anything(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    fake = FakeDialog(monkeypatch)
    fake.finish.set()  # 萬一真的開了(守門壞掉),立刻返回
    headers = {"host": "evil.example:8761"} if why == "rebinding" else {}
    if why == "server":
        monkeypatch.setattr(settings, "MODE", "server")
    if why == "platform":
        monkeypatch.setattr(router, "PLATFORM", "linux")
    async with _from_ip("192.168.1.9" if why == "remote" else "127.0.0.1") as caller:
        response = await caller.put(URL, json=BODY, headers=headers)
    assert len(fake.specs) == 0
    assert (response.status_code, response.json()) == (403, {"detail": FAILED})


async def test_put_while_one_is_open_is_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDialog(monkeypatch)
    first = asyncio.create_task(client.put(URL, json=BODY))
    assert await asyncio.to_thread(fake.opened.wait, 3)
    second = await asyncio.wait_for(client.put(URL, json=BODY), 3)
    assert (second.status_code, second.json()) == (409, {"detail": BUSY})
    assert len(fake.specs) == 1
    fake.choose(["D:\\a"])
    assert (await asyncio.wait_for(first, 3)).json() == {"paths": ["D:\\a"]}


async def test_put_failure_is_500_without_technical_details(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDialog(monkeypatch)
    fake.error = dialog.DialogError("Show failed (HRESULT 0x80004005)")
    assert await _put(client, fake, None) == (500, {"detail": FAILED})


async def test_put_rejects_an_unknown_kind(client: AsyncClient) -> None:
    response = await client.put(URL, json={**BODY, "kind": "graphs"})
    assert response.status_code == 422


def test_only_get_and_put_exist_on_the_picker_path() -> None:
    """`POST` 不帶本體是瀏覽器的簡單請求,任何網頁都能不經預檢就讓視窗跳出來。"""
    methods: list[str] = []
    for context in iter_route_contexts(app.routes):
        if getattr(context, "path", None) == URL:
            methods.extend(getattr(context, "methods", None) or [])
    assert methods, "掃不到選擇視窗的路由"
    assert sorted(methods) == ["GET", "PUT"]


@pytest.mark.parametrize(
    ("origin", "allowed"), [("https://evil.example", None), ("http://localhost:5173", "http://localhost:5173")]
)
async def test_cross_origin_preflight(client: AsyncClient, origin: str, allowed: str | None) -> None:
    response = await client.options(
        URL,
        headers={
            "origin": origin,
            "access-control-request-method": "PUT",
            "access-control-request-headers": "content-type",
        },
    )
    assert response.headers.get("access-control-allow-origin") == allowed
