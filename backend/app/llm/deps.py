"""閘道的取得點(FastAPI 依賴;索引工作也經它取得,測試可替換)。"""

from app.database import async_session_factory
from app.llm.gateway import LlmGateway
from app.llm.transport import GeminiTransport

_default: LlmGateway | None = None
_override: LlmGateway | None = None


def set_gateway_override(gateway: LlmGateway | None) -> None:
    """測試用:換掉閘道(傳 None 還原)。"""
    global _override
    _override = gateway


def get_gateway() -> LlmGateway:
    global _default
    if _override is not None:
        return _override
    if _default is None:
        _default = LlmGateway(GeminiTransport(), async_session_factory)
    return _default
