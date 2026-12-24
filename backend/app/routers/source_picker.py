"""選擇視窗端點:只做 HTTP 的事;邏輯在 app.services.source_picker(design D4)。

開視窗用 `PUT`:不是瀏覽器的簡單請求,跨來源一定先預檢,而 CORS 允許清單擋下(同元件下載端點)。
"""

import sys

from fastapi import APIRouter, HTTPException, Request

from app.runtime_mode import current_mode
from app.schemas.source_picker import PickerAvailability, PickRequest, PickResponse
from app.services.source_picker import access, service

router = APIRouter(prefix="/source-picker", tags=["source-picker"])

PLATFORM = sys.platform  # 測試替換點

REASON_FAILED = "選擇視窗打不開,請改用輸入路徑"
REASON_BUSY = "選擇視窗已經開著,請先在那個視窗選擇或取消"


def _refusal(request: Request) -> access.Refusal | None:
    server = request.scope.get("server")
    return access.refusal(
        current_mode().value,
        PLATFORM,
        None if request.client is None else request.client.host,
        None if server is None else server[0],
        request.headers.get("host"),
    )


@router.get("/", response_model=PickerAvailability)
async def availability(request: Request) -> PickerAvailability:
    reason = _refusal(request)
    return PickerAvailability(available=reason is None, reason=reason)


@router.put("/", response_model=PickResponse)
async def pick(payload: PickRequest, request: Request) -> PickResponse:
    # 開窗前自己再判一次:不能只靠前端先問過
    if _refusal(request) is not None:
        raise HTTPException(status_code=403, detail=REASON_FAILED)
    try:
        paths = await service.pick(payload.kind, payload.mode, payload.initial, request.is_disconnected)
    except service.PickerBusyError as exc:
        raise HTTPException(status_code=409, detail=REASON_BUSY) from exc
    except service.PickerFailedError as exc:
        raise HTTPException(status_code=500, detail=REASON_FAILED) from exc
    return PickResponse(paths=paths)
