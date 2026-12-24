"""A web layer's exceptions come out of the mailer once it registers them.

``tempest-fastapi-sdk`` declares ``class EmailDeliveryException(AppException,
EmailDeliveryError)`` and registers it, so a FastAPI user keeps catching the
old class. ``FakeAppException`` has the constructor of the SDK's
``AppException`` without importing the SDK.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from typing import Any

import pytest

from tempest_common.email import EmailDeliveryError, EmailUtils
from tempest_common.errors import TempestError, register_error_class


class FakeAppException(Exception):  # noqa: N818
    """Stand-in for the SDK's ``AppException``."""

    status_code: int = 500
    message: str = "Internal server error"
    code: str = "INTERNAL_SERVER_ERROR"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        cls = type(self)
        self.code = code if code is not None else cls.code
        self.details: dict[str, Any] = dict(details or {})
        self.message = message if message is not None else cls.message
        super().__init__(self.message)


class EmailDeliveryException(FakeAppException, EmailDeliveryError):  # noqa: N818
    """The SDK's class, as the shim will declare it."""

    status_code: int = 503
    message: str = "The e-mail server could not be reached; try again later"
    code: str = "EMAIL_UNAVAILABLE"


@pytest.fixture
def registered() -> Iterator[None]:
    """Register the web layer's class and restore the registry after."""
    previous = register_error_class(EmailDeliveryError, EmailDeliveryException)
    yield
    register_error_class(EmailDeliveryError, previous)


def unreachable() -> EmailUtils:
    """Build a mailer pointed at a port nothing listens on.

    Returns:
        EmailUtils: The mailer.
    """
    return EmailUtils("127.0.0.1", 1, from_addr="bot@example.com", timeout=5.0)


async def test_the_old_class_catches_the_failure(registered: None) -> None:
    with pytest.raises(EmailDeliveryException) as caught:
        await unreachable().send("a@example.com", "s", "b")
    assert isinstance(caught.value, FakeAppException)
    assert isinstance(caught.value, EmailDeliveryError)
    assert (caught.value.status_code, caught.value.code, caught.value.message) == (
        503,
        "EMAIL_UNAVAILABLE",
        "The e-mail server could not be reached; try again later",
    )
    assert caught.value.details == {}


async def test_without_a_registration_the_common_class_comes_out() -> None:
    with pytest.raises(EmailDeliveryError) as caught:
        await unreachable().send("a@example.com", "s", "b")
    assert type(caught.value) is EmailDeliveryError
    assert isinstance(caught.value, TempestError)


def test_importing_the_package_loads_neither_extra() -> None:
    """``aiosmtplib`` and Jinja2 stay out until a mailer needs them."""
    probe = (
        "import tempest_common.email, tempest_common.testing, sys; "
        "print([m for m in ('aiosmtplib', 'jinja2') if m in sys.modules])"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"
