"""語音轉寫的對外契約(design D6)。"""

from pydantic import BaseModel


class TranscribeResult(BaseModel):
    text: str
    cost_usd: float | None
