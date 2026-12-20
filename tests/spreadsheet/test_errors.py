"""Error bridge and lazy-init tests for ``tempest_common.spreadsheet``."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Mapping
from typing import Any

import pytest

from tempest_common.errors import (
    InvalidInputError,
    PayloadTooLargeError,
    TempestError,
    make_error,
    register_error_class,
)
from tempest_common.spreadsheet import (
    GoogleSheetAccessError,
    GoogleSheetRowError,
    InvalidSpreadsheetError,
    SheetNotFoundError,
    SpreadsheetRowError,
    SpreadsheetTooLargeError,
)


class FakeHTTPException(Exception):  # noqa: N818
    """Minimal stand-in for ``fastapi.HTTPException``."""

    def __init__(
        self,
        status_code: int,
        detail: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        """Store status, detail and headers.

        Args:
            status_code (int): HTTP status.
            detail (Any): Error detail.
            headers (Mapping[str, str] | None): Response headers.
        """
        self.status_code = status_code
        self.detail = detail
        self.headers = headers


class FakeAppException(FakeHTTPException):
    """Minimal stand-in for ``tempest_fastapi_sdk.exceptions.AppException``."""

    status_code: int = 500
    message: str = "Internal server error"
    code: str = "INTERNAL_SERVER_ERROR"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Mirror ``AppException.__init__``.

        Args:
            message (str | None): Human-readable message.
            code (str | None): Machine code.
            status_code (int | None): HTTP status.
            details (dict[str, Any] | None): Structured context.
            headers (dict[str, str] | None): Response headers.
        """
        cls = type(self)
        self.code = code if code is not None else cls.code
        self.details: dict[str, Any] = details or {}
        self.message = message if message is not None else cls.message
        super().__init__(
            status_code=status_code if status_code is not None else cls.status_code,
            detail=self.message,
            headers=headers,
        )


CASES: list[tuple[type[TempestError], type[TempestError], int, str]] = [
    (InvalidSpreadsheetError, InvalidInputError, 422, "SPREADSHEET_INVALID"),
    (SheetNotFoundError, InvalidInputError, 422, "SPREADSHEET_SHEET_NOT_FOUND"),
    (SpreadsheetRowError, InvalidInputError, 422, "SPREADSHEET_ROW_INVALID"),
    (SpreadsheetTooLargeError, PayloadTooLargeError, 413, "SPREADSHEET_TOO_LARGE"),
    (GoogleSheetAccessError, TempestError, 502, "GOOGLE_SHEET_UNAVAILABLE"),
    (GoogleSheetRowError, SpreadsheetRowError, 422, "GOOGLE_SHEET_ROW_INVALID"),
]


@pytest.mark.parametrize(("cls", "category", "status", "code"), CASES)
def test_without_registration_make_error_returns_common_class(
    cls: type[TempestError],
    category: type[TempestError],
    status: int,
    code: str,
) -> None:
    """Each spreadsheet error inherits its category, code and status."""
    assert issubclass(cls, category)
    error = make_error(cls, "custom", details={"row": 2})
    assert type(error) is cls
    assert error.code == code
    assert error.status_code == status
    assert error.message == "custom"
    assert error.details == {"row": 2}


@pytest.mark.parametrize(("cls", "category", "status", "code"), CASES)
def test_with_registered_http_subclass_make_error_preserves_fields(
    cls: type[TempestError],
    category: type[TempestError],
    status: int,
    code: str,
) -> None:
    """A registered HTTP subclass replaces the common class and keeps fields."""

    class RegisteredError(FakeAppException, cls):  # type: ignore[valid-type,misc]
        """Simulated SDK exception class."""

        code = cls.code
        status_code = cls.status_code

    previous = register_error_class(cls, RegisteredError)
    try:
        error = make_error(cls, "boom", details={"sheet": "Dados"})
        assert type(error) is RegisteredError
        assert isinstance(error, FakeHTTPException)
        assert isinstance(error, cls)
        assert isinstance(error, category)
        assert error.code == code
        assert error.message == "boom"
        assert error.detail == "boom"
        assert error.status_code == status
        assert error.details == {"sheet": "Dados"}
    finally:
        register_error_class(cls, previous)


def test_package_import_is_lazy_and_blocks_openpyxl() -> None:
    """Importing ``tempest_common.spreadsheet`` loads no submodule or openpyxl."""
    code = (
        "import sys\n"
        "sys.modules['openpyxl'] = None\n"
        "import tempest_common.spreadsheet as ss\n"
        "prefix = 'tempest_common.spreadsheet.'\n"
        "loaded = [m for m in sys.modules if m.startswith(prefix)]\n"
        "assert not loaded, loaded\n"
        "assert 'SheetWriter' in ss.__all__\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
