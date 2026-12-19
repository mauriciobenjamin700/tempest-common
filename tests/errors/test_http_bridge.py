"""The arrangement ``tempest-fastapi-sdk`` will use, proven without FastAPI.

The SDK declares ``class PasswordTooLongException(ValidationException,
PasswordTooLongError)``, where ``ValidationException`` descends from
``AppException(fastapi.HTTPException)``, and registers it for the
framework-free class. This package cannot import FastAPI, so the three
classes below copy the constructors that matter, read from
``fastapi`` 0.166.0 / ``starlette`` 1.10.0 (the SDK's lock on 2026-12-19):

* ``starlette.exceptions.HTTPException.__init__`` sets ``status_code``,
  ``detail`` and ``headers`` and does **not** call ``super().__init__`` --
  so ``TempestError.__init__`` never runs on the SDK class, and every
  attribute has to come from ``AppException``;
* ``fastapi.HTTPException.__init__`` forwards to it;
* ``AppException.__init__`` sets ``code``, ``details`` and ``message``
  from its arguments, falling back to the class attributes.

What the test pins: ``except PasswordTooLongError`` catches the SDK class,
``isinstance(..., HTTPException)`` holds, ``code``/``details`` survive, and
the MRO linearizes with both families in it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from tempest_common.errors import (
    ErrorKindEnum,
    InvalidInputError,
    TempestError,
    make_error,
    register_error_class,
)


class FakeStarletteHTTPException(Exception):  # noqa: N818
    """``starlette.exceptions.HTTPException``, constructor only."""

    def __init__(
        self,
        status_code: int,
        detail: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        """Mirror starlette: set the three attributes, skip ``super()``.

        Args:
            status_code (int): HTTP status.
            detail (str | None): Response detail.
            headers (Mapping[str, str] | None): Response headers.
        """
        self.status_code = status_code
        self.detail = detail
        self.headers = headers


class FakeHTTPException(FakeStarletteHTTPException):
    """``fastapi.HTTPException``: forwards to starlette's."""

    def __init__(
        self,
        status_code: int,
        detail: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        """Forward like FastAPI does.

        Args:
            status_code (int): HTTP status.
            detail (Any): Response detail.
            headers (Mapping[str, str] | None): Response headers.
        """
        super().__init__(status_code=status_code, detail=detail, headers=headers)


class FakeAppException(FakeHTTPException):
    """``tempest_fastapi_sdk``'s ``AppException``, constructor only."""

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
            message (str | None): Override the class message.
            code (str | None): Override the class code.
            status_code (int | None): Override the class status.
            details (dict[str, Any] | None): Context.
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


class FakeValidationException(FakeAppException):
    """``ValidationException``: the SDK's generic ``422``."""

    status_code: int = 422
    message: str = "Validation error"
    code: str = "VALIDATION_ERROR"


class PasswordTooLongError(InvalidInputError):
    """The framework-free class a 0.4.0 module would raise."""

    message: str = "Password is too long"
    code: str = "PASSWORD_TOO_LONG"


class PasswordTooLongException(  # noqa: N818
    FakeValidationException, PasswordTooLongError
):
    """The SDK's class: its exception first, the framework-free one second.

    Declares ``code``, as the SDK's ``InheritedErrorCodeWarning`` requires;
    :class:`TestCodeWithoutDeclaringIt` shows ``make_error`` keeps the code
    even when it does not.
    """

    code: str = "PASSWORD_TOO_LONG"


@pytest.fixture
def registered() -> None:
    """Register the SDK class, as the SDK would at import."""
    register_error_class(PasswordTooLongError, PasswordTooLongException)


@pytest.mark.usefixtures("registered")
class TestTheRegisteredClass:
    def test_the_framework_free_except_catches_it(self) -> None:
        with pytest.raises(PasswordTooLongError) as caught:
            raise make_error(PasswordTooLongError, details={"max_bytes": 72})
        assert type(caught.value) is PasswordTooLongException

    def test_it_is_the_web_layers_exception(self) -> None:
        error = make_error(PasswordTooLongError)
        assert isinstance(error, FakeHTTPException)
        assert isinstance(error, FakeValidationException)
        assert isinstance(error, InvalidInputError)
        assert isinstance(error, TempestError)

    def test_code_details_and_status_are_preserved(self) -> None:
        error = make_error(PasswordTooLongError, "too long", details={"max_bytes": 72})
        assert error.code == "PASSWORD_TOO_LONG"
        assert error.details == {"max_bytes": 72}
        assert error.message == "too long"
        assert error.status_code == 422
        assert isinstance(error, FakeHTTPException)
        assert error.detail == "too long"

    def test_the_kind_comes_from_the_framework_free_side(self) -> None:
        assert make_error(PasswordTooLongError).kind is ErrorKindEnum.INVALID_INPUT


class TestTheMRO:
    def test_it_linearizes_with_both_families(self) -> None:
        mro = PasswordTooLongException.__mro__
        assert mro[:5] == (
            PasswordTooLongException,
            FakeValidationException,
            FakeAppException,
            FakeHTTPException,
            FakeStarletteHTTPException,
        )
        assert mro[5:9] == (
            PasswordTooLongError,
            InvalidInputError,
            TempestError,
            Exception,
        )

    def test_the_shared_attributes_resolve_to_the_web_side_first(self) -> None:
        """Both declare ``status_code``/``message``; the values agree."""
        assert PasswordTooLongException.status_code == 422
        assert PasswordTooLongError.status_code == 422


class TestCodeWithoutDeclaringIt:
    """A replacement that forgets ``code`` still answers the right one."""

    def test_make_error_passes_the_framework_free_code(self) -> None:
        class ForgetfulError(FakeValidationException, PasswordTooLongError):
            """No ``code`` in the body: the MRO finds ``VALIDATION_ERROR``."""

        assert ForgetfulError.code == "VALIDATION_ERROR"
        register_error_class(PasswordTooLongError, ForgetfulError)
        assert make_error(PasswordTooLongError).code == "PASSWORD_TOO_LONG"
