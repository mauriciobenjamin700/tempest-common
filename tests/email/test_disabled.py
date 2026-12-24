"""``EmailUtils(enabled=False)`` — the e-mail half of the kill-switch."""

from __future__ import annotations

import sys

import pytest

from tempest_common.email import EmailUtils
from tempest_common.storage import IntegrationDisabledError


def disabled_mailer() -> EmailUtils:
    """Build the mailer of a deployment that switched e-mail off.

    Returns:
        EmailUtils: A mailer built with ``enabled=False``.
    """
    return EmailUtils("localhost", 1025, from_addr="noreply@localhost", enabled=False)


async def test_send_refuses_before_connecting() -> None:
    with pytest.raises(IntegrationDisabledError) as error:
        await disabled_mailer().send("a@acme.com", "subject", "body")
    assert error.value.status_code == 503
    assert error.value.details == {"integration": "email"}
    assert error.value.integration == "email"


async def test_send_many_refuses_even_an_empty_batch() -> None:
    """An empty recipient list must not hide that nothing could be sent."""
    with pytest.raises(IntegrationDisabledError):
        await disabled_mailer().send_many([], "subject", "body")


def test_require_enabled_is_the_public_check() -> None:
    with pytest.raises(IntegrationDisabledError):
        disabled_mailer().require_enabled()
    EmailUtils("h", 25, from_addr="a@acme.com").require_enabled()


def test_builds_without_the_email_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "aiosmtplib", None)
    assert disabled_mailer().enabled is False
    with pytest.raises(ImportError, match=r"tempest-common\[email\]"):
        EmailUtils("h", 25, from_addr="a@acme.com")
