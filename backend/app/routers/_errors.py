"""把服務層的錯誤對應成 HTTP:`{"detail": "<中文原因>"}`(design D11)。"""

from fastapi import HTTPException

from app.services.library.errors import (
    ConflictError,
    InvalidInputError,
    LibraryError,
    NotFoundError,
    OutOfRangeError,
)
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError


def to_http(exc: Exception) -> HTTPException:
    if isinstance(exc, KbLocationError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, OutOfRangeError):
        return HTTPException(status_code=422, detail=exc.message)
    if isinstance(exc, InvalidInputError):
        return HTTPException(status_code=400, detail=exc.message)
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=exc.message)
    if isinstance(exc, ConflictError | KbFileError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, LibraryError):
        return HTTPException(status_code=400, detail=exc.message)
    raise exc
