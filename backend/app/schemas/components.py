"""元件端點的回應形狀(design D11)。🔴 改欄位要同時改 `frontend/src/services/components.ts`。"""

from typing import Literal

from pydantic import BaseModel


class ComponentJobRead(BaseModel):
    phase: Literal["downloading", "installing"]
    done_bytes: int
    total_bytes: int


class ComponentRead(BaseModel):
    id: str
    name: str
    state: Literal["unsupported", "not_installed", "installed", "incompatible", "broken"]
    installed_version: int | None
    action: Literal["install", "update"] | None
    available: bool  # 按下去會不會被受理
    download_bytes: int | None
    reason: str | None  # 狀態的說明
    error: str | None  # 上次工作失敗的原因
    job: ComponentJobRead | None
