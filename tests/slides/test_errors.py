"""Error bridge, lazy-import and missing-extra tests for ``tempest_common.slides``."""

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
from tempest_common.slides import (
    MarkdownArchiveError,
    MarkdownPdfRenderer,
    SlideSourceEmptyError,
    SlideSourceTooLargeError,
    parse_answer_key,
    parse_slides,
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
    (SlideSourceEmptyError, InvalidInputError, 422, "SLIDES_SOURCE_EMPTY"),
    (SlideSourceTooLargeError, PayloadTooLargeError, 413, "SLIDES_SOURCE_TOO_LARGE"),
    (MarkdownArchiveError, InvalidInputError, 422, "MARKDOWN_ARCHIVE_INVALID"),
]


@pytest.mark.parametrize(("cls", "category", "status", "code"), CASES)
def test_without_registration_make_error_returns_common_class(
    cls: type[TempestError],
    category: type[TempestError],
    status: int,
    code: str,
) -> None:
    """Each slides error inherits its category, code and status."""
    assert issubclass(cls, category)
    error = make_error(cls, "custom", details={"k": "v"})
    assert type(error) is cls
    assert error.code == code
    assert error.status_code == status
    assert error.message == "custom"
    assert error.details == {"k": "v"}


class TestRaiseSites:
    """What each entry point raises, field by field.

    The expected values are the ones ``tempest-fastapi-sdk`` 1.9.0 answers
    with for the same input.
    """

    @pytest.mark.parametrize("parse", [parse_slides, parse_answer_key])
    def test_empty_source(self, parse: Any) -> None:
        """An empty source carries the class defaults and no details."""
        with pytest.raises(SlideSourceEmptyError) as caught:
            parse("  \n ")
        assert caught.value.message == "The source text is empty"
        assert caught.value.details == {}

    @pytest.mark.parametrize("parse", [parse_slides, parse_answer_key])
    def test_oversized_source(self, parse: Any) -> None:
        """The limit is in the message and in ``details``."""
        with pytest.raises(SlideSourceTooLargeError) as caught:
            parse("x" * 11, max_chars=10)
        assert caught.value.message == (
            "The source text exceeds the maximum of 10 characters"
        )
        assert caught.value.details == {"limit": 10}

    async def test_bad_archive(self) -> None:
        """The failed check is in ``details["reason"]``."""
        with pytest.raises(MarkdownArchiveError) as caught:
            await MarkdownPdfRenderer().render_archive(b"not a zip")
        assert caught.value.message == "The archive is not a valid Markdown bundle"
        assert caught.value.details == {"reason": "not_a_zip"}


@pytest.mark.parametrize(
    ("cls", "source", "message", "details"),
    [
        (SlideSourceEmptyError, "", "The source text is empty", {}),
        (
            SlideSourceTooLargeError,
            "x" * 11,
            "The source text exceeds the maximum of 10 characters",
            {"limit": 10},
        ),
    ],
)
def test_the_raise_sites_build_the_registered_subclass(
    cls: type[TempestError], source: str, message: str, details: dict[str, Any]
) -> None:
    """A registered HTTP subclass is what the parser raises, fields intact."""

    class RegisteredError(FakeAppException, cls):  # type: ignore[valid-type,misc]
        """Simulated SDK exception class."""

        code = cls.code
        status_code = cls.status_code

    previous = register_error_class(cls, RegisteredError)
    try:
        with pytest.raises(cls) as caught:
            parse_slides(source, max_chars=10)
    finally:
        register_error_class(cls, previous)
    error = caught.value
    assert type(error) is RegisteredError
    assert isinstance(error, FakeHTTPException)
    assert error.code == cls.code
    assert error.status_code == cls.status_code
    assert error.message == message
    assert error.detail == message
    assert error.details == details


def test_import_parses_without_any_engine() -> None:
    """Importing the package and parsing need no optional distribution."""
    code = (
        "import sys\n"
        "for name in ('weasyprint', 'jinja2', 'pptx', 'docx', 'markdown',\n"
        "             'playwright'):\n"
        "    sys.modules[name] = None\n"
        "from tempest_common.slides import parse_slides, SlideRenderer\n"
        "deck = parse_slides('Lesson 1: A\\nTitle\\nSome text here.')\n"
        "print(SlideRenderer().markdown(deck).count('Some text here.'))\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "1"


@pytest.mark.parametrize(
    ("blocked", "call"),
    [
        ("weasyprint", "SlideRenderer().pdf(deck)"),
        ("jinja2", "SlideRenderer().pdf(deck)"),
        ("pptx", "SlideRenderer().pptx(deck)"),
        ("docx", "SlideRenderer().docx(deck)"),
        ("markdown", "MarkdownPdfRenderer().render('# A')"),
    ],
)
def test_missing_extra_names_common_and_sdk_extras(blocked: str, call: str) -> None:
    """Every lazy engine names both the common and the SDK ``[slides]`` extra."""
    code = (
        f"import asyncio, sys; sys.modules[{blocked!r}] = None\n"
        "from tempest_common.slides import (\n"
        "    MarkdownPdfRenderer, SlideRenderer, parse_slides)\n"
        "deck = parse_slides('Lesson 1: A\\nTitle\\nSome text here.')\n"
        "try:\n"
        f"    asyncio.run({call})\n"
        "except ImportError as exc:\n"
        "    print(exc)\n"
        "else:\n"
        "    raise AssertionError('expected ImportError')\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "tempest-common[slides]" in result.stdout
    assert "tempest-fastapi-sdk[slides]" in result.stdout
