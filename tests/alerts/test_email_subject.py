"""The alert e-mail subject is one header-safe line (tempest-fastapi-sdk#992).

``EmailAlertChannel.subject`` used to replace only ``\\n``. A title holding
``\\r`` — the ``code`` of an app crash report comes from a public endpoint —
reached ``EmailMessage``, which refuses the ``Subject`` header with
``ValueError``, and the alert was never e-mailed.
"""

from __future__ import annotations

import pytest

from tempest_common.alerts import (
    AlertNotifier,
    AlertSchema,
    AlertSourceEnum,
    EmailAlertChannel,
)
from tests.alerts._fakes import FakeMailer, MessageMailer, fixed_recipients

HOSTILE_TITLE: str = "App error on ios 1.0: E\r\nBcc: x@evil.test"
"""A title whose ``code`` carries a CR LF and a header after it."""


def _alert(title: str, environment: str | None = None) -> AlertSchema:
    """Build an alert with ``title``.

    Args:
        title (str): The alert title.
        environment (str | None): The environment label.

    Returns:
        AlertSchema: The alert.
    """
    return AlertSchema(
        source=AlertSourceEnum.APP_ERROR,
        fingerprint="fp-992",
        title=title,
        summary="boom",
        environment=environment,
    )


class TestSubject:
    """Every whitespace run collapses to one space."""

    @pytest.mark.parametrize(
        ("prefix", "title", "environment", "expected"),
        [
            (
                "[ALERT]",
                HOSTILE_TITLE,
                None,
                "[ALERT] App error on ios 1.0: E Bcc: x@evil.test",
            ),
            ("[ALERTA]\n", "boom", None, "[ALERTA] boom"),
            ("[ALERT]", "a\tb\x0bc\x0cd\re", "prod\r\n", "[ALERT] [prod] a b c d e"),
            ("", "  boom  ", None, "boom"),
        ],
    )
    def test_subject_is_a_single_line(
        self, prefix: str, title: str, environment: str | None, expected: str
    ) -> None:
        channel = EmailAlertChannel(FakeMailer(), subject_prefix=prefix)

        assert channel.subject(_alert(title, environment)) == expected


class TestDelivery:
    """A real ``EmailMessage`` accepts the subject, so the alert goes out."""

    async def test_a_hostile_title_is_still_emailed(self) -> None:
        mailer = MessageMailer()
        notifier = AlertNotifier(
            EmailAlertChannel(mailer, subject_prefix="[ALERTA]\n"),
            fixed_recipients(["ops@example.test"]),
        )

        assert await notifier.notify(_alert(HOSTILE_TITLE)) is True
        [message] = mailer.messages
        assert message["Subject"] == "[ALERTA] App error on ios 1.0: E Bcc: x@evil.test"
        assert message["Bcc"] is None

    async def test_the_raw_title_would_have_been_refused(self) -> None:
        """The line break is what ``EmailMessage`` refuses."""
        with pytest.raises(ValueError):
            await MessageMailer().send(["ops@example.test"], HOSTILE_TITLE, "body")
