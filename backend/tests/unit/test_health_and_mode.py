from httpx import AsyncClient

from app.version import VERSION


async def test_health_reports_ok_and_version(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == VERSION


async def test_version_endpoint_matches_version_file_reader(client: AsyncClient) -> None:
    response = await client.get("/api/v1/version")
    assert response.json() == {"version": VERSION}


async def test_default_mode_is_desktop(client: AsyncClient) -> None:
    response = await client.get("/api/v1/mode")
    assert response.json()["mode"] == "desktop"
