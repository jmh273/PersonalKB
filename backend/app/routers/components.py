"""選用元件端點:只做 HTTP 的事;邏輯在 app.services.components(design D11)。

開始下載用 `PUT`、其餘用 `DELETE`,不用無本體的 `POST`:後者是瀏覽器的簡單請求,
任何網頁都能不經預檢就觸發下載。
"""

from typing import Any

from fastapi import APIRouter, HTTPException

from app.schemas.components import ComponentRead
from app.services.components import installer, pins, status

router = APIRouter(prefix="/components", tags=["components"])


def _read_ocr() -> ComponentRead:
    current = status.detect()
    progress = installer.job()
    pin = pins.OCR_PIN
    fields: dict[str, Any] = {
        "id": status.COMPONENT_ID,
        "name": status.DISPLAY_NAME,
        "state": current.state,
        "installed_version": current.installed_version,
        "action": current.action,
        "available": installer.refusal(current) is None,
        "download_bytes": None if pin is None else pin.zip_bytes,
        "reason": current.reason,
        "error": installer.last_error(),
        "job": None
        if progress is None
        else {
            "phase": progress.phase,
            "done_bytes": progress.done_bytes,
            "total_bytes": progress.total_bytes,
        },
    }
    return ComponentRead.model_validate(fields)


@router.get("/", response_model=list[ComponentRead])
async def list_components() -> list[ComponentRead]:
    return [_read_ocr()]


@router.put("/ocr", response_model=ComponentRead, status_code=202)
async def download_ocr() -> ComponentRead:
    try:
        installer.start_download()
    except installer.InstallRefusedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _read_ocr()


@router.delete("/ocr/job", response_model=ComponentRead)
async def cancel_ocr_job() -> ComponentRead:
    try:
        await installer.cancel()
    except installer.InstallRefusedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _read_ocr()


@router.delete("/ocr", response_model=ComponentRead)
async def remove_ocr() -> ComponentRead:
    try:
        await installer.remove()
    except installer.NotInstalledError as exc:
        raise HTTPException(status_code=404, detail="沒有安裝元件") from exc
    except installer.InstallRefusedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _read_ocr()
