"""語音轉寫端點:只做 HTTP 的事;邏輯在 app.services.speech。

請求本體是原始 WAV 位元組(不走 multipart,design D6);不保存錄音。
"""

from fastapi import APIRouter, Depends, HTTPException, Request

from app.llm.deps import get_gateway
from app.llm.errors import HTTP_STATUS, LlmError
from app.llm.gateway import LlmGateway
from app.schemas.speech import TranscribeResult
from app.services import speech as service
from app.services.library.errors import InvalidInputError

router = APIRouter(prefix="/speech", tags=["speech"])

TOO_LONG = "錄音太長,請在 2 分鐘內"


@router.post("/transcribe", response_model=TranscribeResult)
async def transcribe(
    request: Request, gateway: LlmGateway = Depends(get_gateway)
) -> TranscribeResult:
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > service.MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail=TOO_LONG)  # 不讀本體
    audio = await request.body()
    try:
        outcome = await service.transcribe(gateway, audio, request.headers.get("content-type"))
    except InvalidInputError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    except service.AudioTooLargeError as exc:
        raise HTTPException(status_code=413, detail=exc.message) from exc
    except service.UnsupportedAudioError as exc:
        raise HTTPException(status_code=415, detail=exc.message) from exc
    except LlmError as exc:
        raise HTTPException(status_code=HTTP_STATUS[exc.code], detail=exc.message) from exc
    return TranscribeResult(text=outcome.text, cost_usd=outcome.cost_usd)
