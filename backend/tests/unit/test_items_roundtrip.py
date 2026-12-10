"""建立再讀回:骨架的冒煙與這裡的測試都靠它走過序列化與資料庫路徑。

空集合的成功回應不是涵蓋證據:序列化器在沒有資料時一次都不會被呼叫。所以一律先建立、再重新讀取。
"""

from httpx import AsyncClient


async def test_created_item_is_readable_again(client: AsyncClient) -> None:
    created = await client.post("/api/v1/items/", json={"name": "roundtrip"})
    assert created.status_code == 201
    item_id = created.json()["id"]

    # 重新讀取,不只信 POST 的回應:回應正確而資料沒寫進去是最貴的一類缺陷。
    fetched = await client.get(f"/api/v1/items/{item_id}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "roundtrip"
    assert fetched.json()["created_at"]

    listed = await client.get("/api/v1/items/")
    assert listed.status_code == 200
    assert item_id in [row["id"] for row in listed.json()]


async def test_unknown_item_is_404(client: AsyncClient) -> None:
    response = await client.get("/api/v1/items/999999")
    assert response.status_code == 404


async def test_empty_name_is_rejected(client: AsyncClient) -> None:
    response = await client.post("/api/v1/items/", json={"name": ""})
    assert response.status_code == 422
