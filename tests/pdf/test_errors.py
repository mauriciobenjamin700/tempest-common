"""Error bridge, lazy-init and missing-extra tests for ``tempest_common.pdf``."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Mapping
from typing import Any

import pytest

from tempest_common.errors import (
    InvalidInputError,
    NotFoundError,
    TempestError,
    make_error,
    register_error_class,
)
from tempest_common.pdf import (
    AssetRefused,
    PdfDecryptError,
    PdfExtractError,
    TemplateNotFound,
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
    (AssetRefused, InvalidInputError, 422, "PDF_ASSET_REFUSED"),
    (TemplateNotFound, NotFoundError, 404, "PDF_TEMPLATE_NOT_FOUND"),
    (PdfDecryptError, InvalidInputError, 400, "PDF_DECRYPT_FAILED"),
    (PdfExtractError, InvalidInputError, 422, "PDF_EXTRACT_FAILED"),
]


@pytest.mark.parametrize(("cls", "category", "status", "code"), CASES)
def test_without_registration_make_error_returns_common_class(
    cls: type[TempestError],
    category: type[TempestError],
    status: int,
    code: str,
) -> None:
    """Each PDF error inherits its category, code and status."""
    assert issubclass(cls, category)
    error = make_error(cls, "custom", details={"k": "v"})
    assert type(error) is cls
    assert error.code == code
    assert error.status_code == status
    assert error.message == "custom"
    assert error.details == {"k": "v"}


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
        error = make_error(cls, "boom", details={"page": 2})
        assert type(error) is RegisteredError
        assert isinstance(error, FakeHTTPException)
        assert isinstance(error, cls)
        assert isinstance(error, category)
        assert error.code == code
        assert error.message == "boom"
        assert error.detail == "boom"
        assert error.status_code == status
        assert error.details == {"page": 2}
    finally:
        register_error_class(cls, previous)


def test_package_import_is_lazy_and_blocks_optional_deps() -> None:
    """Importing ``tempest_common.pdf`` loads no submodule or optional library."""
    code = (
        "import sys\n"
        "for name in ('weasyprint', 'jinja2', 'segno', 'pypdf', 'pdfplumber'):\n"
        "    sys.modules[name] = None\n"
        "import tempest_common.pdf as pdf\n"
        "loaded = [m for m in sys.modules if m.startswith('tempest_common.pdf.')]\n"
        "assert not loaded, loaded\n"
        "assert 'PdfRenderer' in pdf.__all__\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("blocked", "snippet", "expected_common", "expected_sdk"),
    [
        (
            "pypdf",
            "from tempest_common.pdf import extract_pdf_text; extract_pdf_text(b'')",
            "tempest-common[pdf-read]",
            "tempest-fastapi-sdk[pdf-read]",
        ),
        (
            "segno",
            "from tempest_common.pdf import qr_data_uri; qr_data_uri('x')",
            "tempest-common[pdf]",
            "tempest-fastapi-sdk[pdf]",
        ),
        (
            "jinja2",
            "from tempest_common.pdf import PdfRenderer; _ = PdfRenderer().environment",
            "tempest-common[pdf]",
            "tempest-fastapi-sdk[pdf]",
        ),
        (
            "weasyprint",
            (
                "from tempest_common.pdf import AssetPolicy, build_url_fetcher; "
                "build_url_fetcher(AssetPolicy())('data:text/plain,ok')"
            ),
            "tempest-common[pdf]",
            "tempest-fastapi-sdk[pdf]",
        ),
        (
            "pdfplumber",
            (
                "import asyncio\n"
                "from tempest_common.pdf import PdfExtractorEnum, read_pdf_pages\n"
                "asyncio.run(read_pdf_pages(b'', extractor=PdfExtractorEnum.LAYOUT))"
            ),
            "tempest-common[pdf-layout]",
            "tempest-fastapi-sdk[pdf-layout]",
        ),
    ],
)
def test_missing_extra_names_common_and_sdk_extras(
    blocked: str,
    snippet: str,
    expected_common: str,
    expected_sdk: str,
) -> None:
    """Every lazy optional import names both the common and the SDK extra."""
    code = (
        f"import sys; sys.modules[{blocked!r}] = None\n"
        "try:\n"
        + "\n".join(f"    {line}" for line in snippet.splitlines())
        + "\nexcept ImportError as exc:\n"
        "    print(exc)\n"
        "else:\n"
        "    raise AssertionError('expected ImportError')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert expected_common in result.stdout
    assert expected_sdk in result.stdout
