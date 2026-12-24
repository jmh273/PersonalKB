"""選擇視窗的對外契約(import-source-picker design D4)。與前端 services/sourcePicker.ts 是同一份契約的兩側。"""

from typing import Literal

from pydantic import BaseModel


class PickerAvailability(BaseModel):
    available: bool
    reason: Literal["server", "remote", "unsupported"] | None


class PickRequest(BaseModel):
    kind: Literal["documents", "recordings"]
    mode: Literal["files", "folder"]
    initial: str


class PickResponse(BaseModel):
    paths: list[str]
