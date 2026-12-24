"""Fakes the alert tests share: a mailer that keeps what it is handed."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from email.message import EmailMessage

from tempest_common.alerts import AlertRecipientsProvider


@dataclass(frozen=True)
class SentEmail:
    """One message handed to :class:`FakeMailer`.

    Attributes:
        to (tuple[str, ...]): Recipients.
        subject (str): Subject line.
        body (str): Plain-text body.
    """

    to: tuple[str, ...]
    subject: str
    body: str


class FakeMailer:
    """An ``AdminMailer`` that stores every message."""

    def __init__(self) -> None:
        """Start with an empty outbox."""
        self.outbox: list[SentEmail] = []

    async def send(self, to: list[str], subject: str, body: str, /) -> None:
        """Keep the message.

        Args:
            to (list[str]): Recipients.
            subject (str): Subject line.
            body (str): Plain-text body.
        """
        self.outbox.append(SentEmail(tuple(to), subject, body))


class MessageMailer:
    """An ``AdminMailer`` that builds a real :class:`EmailMessage`.

    ``EmailMessage`` refuses a header holding a line break, which is what a
    hostile title has to get past.
    """

    def __init__(self) -> None:
        """Start with no message."""
        self.messages: list[EmailMessage] = []

    async def send(self, to: list[str], subject: str, body: str, /) -> None:
        """Assemble the message and keep it.

        Args:
            to (list[str]): Recipients.
            subject (str): Subject line.
            body (str): Plain-text body.
        """
        message = EmailMessage()
        message["To"] = ", ".join(to)
        message["Subject"] = subject
        message.set_content(body)
        self.messages.append(message)


def fixed_recipients(emails: Sequence[str]) -> AlertRecipientsProvider:
    """Build a provider that always answers ``emails``.

    Args:
        emails (Sequence[str]): The addresses.

    Returns:
        AlertRecipientsProvider: The provider.
    """

    async def _provide() -> Sequence[str]:
        """Return the fixed addresses."""
        return list(emails)

    return _provide


__all__: list[str] = ["FakeMailer", "MessageMailer", "SentEmail", "fixed_recipients"]
