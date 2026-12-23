"""Application-level exceptions mapped to HTTP error responses."""


class AppError(Exception):
    """Base class for expected application errors.

    The API layer converts these into consistent JSON error responses of the
    shape ``{"detail": "..."}`` with the given ``status_code``.
    """

    status_code: int = 400

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(AppError):
    """A requested record does not exist."""

    status_code = 404


class ConflictError(AppError):
    """A request conflicts with existing data or constraints."""

    status_code = 409


class BadRequestError(AppError):
    """A request is semantically invalid (e.g. inconsistent references)."""

    status_code = 400


class UnsupportedMediaTypeError(AppError):
    """An uploaded file's type/extension/content is not accepted."""

    status_code = 415


class PayloadTooLargeError(AppError):
    """An uploaded file exceeds the configured size limit."""

    status_code = 413
