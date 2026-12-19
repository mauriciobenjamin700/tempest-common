"""The security modules raise through ``make_error``, so a web layer can swap the class.

Each raise site of :mod:`tempest_common.security` is driven twice: with
nothing registered it raises the framework-free class itself; with a
replacement registered (:func:`tempest_common.errors.register_error_class`)
it raises the replacement, with ``code``, ``details`` and ``message``
preserved. The replacements copy the shape ``tempest-fastapi-sdk`` will
register -- its exception first, the framework-free class second -- using
the constructor fakes of ``tests/errors/test_http_bridge.py``, read from
``fastapi`` 0.166.0 / ``starlette`` 1.10.0.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from tempest_common.errors import (
    TempestError,
    TooManyRequestsError,
    make_error,
    register_error_class,
)
from tempest_common.security import (
    AttemptThrottle,
    ExpiredSignedURLError,
    ExpiredTokenError,
    InMemoryThrottleBackend,
    InvalidSignedURLError,
    InvalidTokenError,
    JWTUtils,
    PasswordTooLongError,
    PasswordUtils,
    sign_path,
    verify_path,
)
from tests.errors.test_http_bridge import (
    FakeAppException,
    FakeHTTPException,
    FakeValidationException,
)

NOW: datetime = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)


class FakeUnauthorizedException(FakeAppException):
    """``UnauthorizedException``."""

    status_code: int = 401
    message: str = "Unauthorized"
    code: str = "UNAUTHORIZED"


class FakeForbiddenException(FakeAppException):
    """``ForbiddenException``."""

    status_code: int = 403
    message: str = "Forbidden"
    code: str = "FORBIDDEN"


class FakeTooManyRequestsException(FakeAppException):
    """``TooManyRequestsException``, constructor only."""

    status_code: int = 429
    message: str = "Too many requests"
    code: str = "TOO_MANY_REQUESTS"


class PasswordTooLongException(  # noqa: N818
    FakeValidationException, PasswordTooLongError
):
    code: str = "VALIDATION_ERROR"


class InvalidTokenException(FakeUnauthorizedException, InvalidTokenError):  # noqa: N818
    code: str = "INVALID_TOKEN"


class ExpiredTokenException(FakeUnauthorizedException, ExpiredTokenError):  # noqa: N818
    code: str = "TOKEN_EXPIRED"


class InvalidSignedURLException(  # noqa: N818
    FakeForbiddenException, InvalidSignedURLError
):
    code: str = "SIGNED_URL_INVALID"


class ExpiredSignedURLException(  # noqa: N818
    FakeForbiddenException, ExpiredSignedURLError
):
    code: str = "SIGNED_URL_EXPIRED"


class TooManyRequestsException(  # noqa: N818
    FakeTooManyRequestsException, TooManyRequestsError
):
    code: str = "TOO_MANY_REQUESTS"


def _raise_password() -> None:
    """Hash a 73-byte password."""
    pytest.importorskip("bcrypt")
    PasswordUtils(rounds=4).hash("a" * 73)


def _raise_invalid_token() -> None:
    """Decode a token signed with another secret."""
    pytest.importorskip("jwt")
    JWTUtils(secret="b" * 32).decode(JWTUtils(secret="a" * 32).encode({"sub": "u"}))


def _raise_expired_token() -> None:
    """Decode a token whose ``exp`` passed."""
    pytest.importorskip("jwt")
    utils = JWTUtils(secret="s" * 32, default_ttl=timedelta(seconds=-1))
    utils.decode(utils.encode({"sub": "u"}))


def _signed() -> tuple[str, int, str]:
    """Sign a path and split it back.

    Returns:
        tuple[str, int, str]: Decoded path, expiry and signature.
    """
    url = sign_path(
        "/files/a.pdf",
        secret="s",
        purpose="files",
        expires_in=timedelta(minutes=5),
        now=NOW,
    )
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    return unquote(parts.path), int(query["expires"][0]), query["signature"][0]


def _raise_invalid_signed_url() -> None:
    """Verify a URL whose ``expires`` was extended."""
    path, expires, signature = _signed()
    verify_path(
        path,
        expires=expires + 1,
        signature=signature,
        secret="s",
        purpose="files",
        now=NOW,
    )


def _raise_expired_signed_url() -> None:
    """Verify an authentic URL at its ``expires`` second."""
    path, expires, signature = _signed()
    verify_path(
        path,
        expires=expires,
        signature=signature,
        secret="s",
        purpose="files",
        now=datetime.fromtimestamp(expires, tz=UTC),
    )


CASES: list[
    tuple[
        Callable[[], None],
        type[TempestError],
        type[TempestError],
        str,
        str,
        dict[str, Any],
    ]
] = [
    (
        _raise_password,
        PasswordTooLongError,
        PasswordTooLongException,
        "VALIDATION_ERROR",
        "password must be at most 72 bytes",
        {"max_bytes": 72, "length_bytes": 73},
    ),
    (
        _raise_invalid_token,
        InvalidTokenError,
        InvalidTokenException,
        "INVALID_TOKEN",
        "Invalid token",
        {},
    ),
    (
        _raise_expired_token,
        ExpiredTokenError,
        ExpiredTokenException,
        "TOKEN_EXPIRED",
        "Token expired",
        {},
    ),
    (
        _raise_invalid_signed_url,
        InvalidSignedURLError,
        InvalidSignedURLException,
        "SIGNED_URL_INVALID",
        "Invalid signed URL",
        {},
    ),
    (
        _raise_expired_signed_url,
        ExpiredSignedURLError,
        ExpiredSignedURLException,
        "SIGNED_URL_EXPIRED",
        "Signed URL has expired",
        {},
    ),
]
"""Raise site, framework-free class, replacement, code, message, details."""

IDS: list[str] = [case[1].__name__ for case in CASES]


@pytest.mark.parametrize(
    ("raise_it", "error_class", "replacement", "code", "message", "details"),
    CASES,
    ids=IDS,
)
class TestRaiseSites:
    def test_without_registration_the_framework_free_class(
        self,
        raise_it: Callable[[], None],
        error_class: type[TempestError],
        replacement: type[TempestError],
        code: str,
        message: str,
        details: dict[str, Any],
    ) -> None:
        assert type(make_error(error_class)) is error_class
        with pytest.raises(error_class) as caught:
            raise_it()
        assert type(caught.value) is error_class
        assert caught.value.code == code
        assert caught.value.message == message
        assert caught.value.details == details

    def test_with_registration_the_replacement(
        self,
        raise_it: Callable[[], None],
        error_class: type[TempestError],
        replacement: type[TempestError],
        code: str,
        message: str,
        details: dict[str, Any],
    ) -> None:
        register_error_class(error_class, replacement)
        with pytest.raises(error_class) as caught:
            raise_it()
        error = caught.value
        assert type(error) is replacement
        assert isinstance(error, FakeHTTPException)
        assert error.code == code
        assert error.message == message
        assert error.details == details
        assert error.status_code == error_class.status_code
        assert error.detail == message


class TestPasswordErrorShape:
    def test_it_is_still_a_value_error(self) -> None:
        assert issubclass(PasswordTooLongError, ValueError)
        assert issubclass(PasswordTooLongException, ValueError)

    def test_the_sdk_shape_linearizes(self) -> None:
        mro = PasswordTooLongException.__mro__
        assert mro.index(FakeValidationException) < mro.index(PasswordTooLongError)
        assert mro.index(PasswordTooLongError) < mro.index(ValueError)


def _throttle() -> AttemptThrottle:
    """Build a one-attempt in-memory throttle.

    Returns:
        AttemptThrottle: The throttle.
    """
    return AttemptThrottle(
        InMemoryThrottleBackend(), max_attempts=1, window_seconds=900
    )


async def _raise_if_blocked(throttle: AttemptThrottle) -> None:
    """Block ``k`` and read it.

    Args:
        throttle (AttemptThrottle): The throttle.
    """
    await throttle.hit("k")
    await throttle.raise_if_blocked("k")


async def _reserve_twice(throttle: AttemptThrottle) -> None:
    """Spend the budget of ``k`` and reserve again.

    Args:
        throttle (AttemptThrottle): The throttle.
    """
    await throttle.reserve("k")
    await throttle.reserve("k")


@pytest.mark.parametrize("raise_it", [_raise_if_blocked, _reserve_twice])
class TestThrottle:
    async def test_without_registration_the_category(
        self, raise_it: Callable[[AttemptThrottle], Awaitable[None]]
    ) -> None:
        with pytest.raises(TooManyRequestsError) as caught:
            await raise_it(_throttle())
        assert type(caught.value) is TooManyRequestsError
        assert caught.value.details == {"retry_after_seconds": 900}

    async def test_with_registration_the_replacement(
        self, raise_it: Callable[[AttemptThrottle], Awaitable[None]]
    ) -> None:
        register_error_class(TooManyRequestsError, TooManyRequestsException)
        with pytest.raises(TooManyRequestsError) as caught:
            await raise_it(_throttle())
        error = caught.value
        assert type(error) is TooManyRequestsException
        assert error.code == "TOO_MANY_REQUESTS"
        assert error.message == "Too many requests"
        assert error.details == {"retry_after_seconds": 900}
        assert error.status_code == 429
