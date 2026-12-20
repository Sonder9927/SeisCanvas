"""User-facing geographic-resource errors with stable machine-readable codes."""

from __future__ import annotations


class GeoError(ValueError):
    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
