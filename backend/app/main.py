from typing import Any

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from app.config import settings
from app.database import get_db
from app.routers import api_router
from app.runtime_mode import Mode, current_mode
from app.version import VERSION, resource_path

app = FastAPI(title="個人知識庫 API", version=VERSION)


def allowed_hosts() -> list[str]:
    """server 模式 Host 標頭的允許清單。localhost 與 127.0.0.1 永遠在(健康檢查與冒煙用)。"""
    configured = [h.strip() for h in settings.ALLOWED_HOSTS.split(",") if h.strip()]
    if "*" in configured:
        return ["*"]
    return list(dict.fromkeys(["localhost", "127.0.0.1", *configured]))


def install_host_guard(target: FastAPI) -> None:
    """掛上 Host 標頭檢查。獨立成函式讓測試能在乾淨的 app 上驗它。

    沒有登入機制的服務至少要擋 DNS rebinding:惡意網頁把自己的網域指到區網 IP,帶的 Host 不在清單內就得到 400。
    """
    target.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts())


if current_mode() is Mode.SERVER:
    # 🔴 只在 server 模式掛(desktop 行為不變)。啟動時模式已驗證過;這裡讀到無法辨識的值會拋例外,不會靜默回落。
    install_host_guard(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
async def health(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    # ⚠️ 這個端點吞掉資料庫例外仍回 ok:「伺服器活著」不等於「資料庫路徑可用」,
    # 所以它 MUST NOT 是冒煙的唯一判準 —— 另外要「建立資料再讀回」。
    try:
        await db.execute(text("SELECT 1"))
        return {"status": "ok", "db": "connected", "version": VERSION}
    except Exception:
        return {"status": "ok", "db": "disconnected", "version": VERSION}


@app.get("/api/v1/version")
async def version() -> dict[str, str]:
    return {"version": VERSION}


@app.get("/api/v1/mode")
async def mode() -> dict[str, str]:
    """目前的執行模式。容器冒煙靠它確認映像裡寫死的模式真的是 server。"""
    return {"mode": current_mode().value, "version": VERSION}


app.include_router(api_router)


class SPAStaticFiles(StaticFiles):
    """非 API 的路徑找不到檔案時回 index.html(前端路由用)。API 路徑的 404 照常往上拋。"""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            accepts_html = "text/html" in Headers(scope=scope).get("accept", "").lower()
            if error.status_code != 404 or scope["path"].startswith("/api/") or not accepts_html:
                raise
            return await super().get_response("index.html", scope)


# 🔴 掛載 MUST 在所有 API 路由之後(它接住所有路徑)。打包版與容器把前端 build 放在 static/;
# 開發模式沒有 static/ 就不掛,由 vite dev server 提供前端。
static_dir = resource_path("static")
if (static_dir / "index.html").is_file():
    app.mount("/", SPAStaticFiles(directory=static_dir, html=True), name="static")
