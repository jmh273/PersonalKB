"""服務層的錯誤(不含 HTTP 狀態碼;router 負責對應)。訊息是給使用者看的原因。"""


class LibraryError(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class InvalidInputError(LibraryError):
    """輸入不合規則(400)。"""


class NotFoundError(LibraryError):
    """找不到(404)。"""


class ConflictError(LibraryError):
    """與現況衝突、作業失敗(409)。"""


class OutOfRangeError(LibraryError):
    """數值超出範圍(422)。"""
