"""Application-level API errors (never internal tracebacks in responses)."""

from __future__ import annotations

from typing import Any


class ApiError(Exception):
    """An error that is safe and useful to return to the local frontend."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        field: str | None = None,
        details: Any | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.field = field
        self.details = details

