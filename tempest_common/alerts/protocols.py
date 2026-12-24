"""The seams an alert travels through: who sends it and who receives it.

Both are :class:`~typing.Protocol` so a service plugs in its own channel
(push, a chat webhook) or its own recipient source without subclassing.
Every required parameter is positional-only, so an implementation may name
it anything — a protocol that describes somebody else's client cannot
demand its parameter names.
"""

from __future__ import annotations

from collections.abc import Awaitable, Sequence
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from tempest_common.alerts.schemas import AlertSchema


class AdminMailer(Protocol):
    """What the e-mail channel needs from a mailer to write to an admin.

    ``EmailUtils`` of ``tempest-fastapi-sdk`` satisfies it as is. Parameters
    are positional-only so an implementation may name them anything.
    """

    def send(self, to: list[str], subject: str, body: str, /) -> Awaitable[None]:
        """Send one plain-text message.

        Args:
            to (list[str]): Recipients.
            subject (str): Subject line.
            body (str): Plain-text body.

        Returns:
            Awaitable[None]: Completes once the message is handed over.
        """
        ...


class AlertChannel(Protocol):
    """Delivers one alert to a list of recipients.

    :class:`~tempest_common.alerts.EmailAlertChannel` is the
    ready-made implementation. A failure raised here is logged and swallowed by
    :class:`~tempest_common.alerts.AlertNotifier`: the alert is the
    side effect of an error, and must never become a second one.
    """

    def send(self, alert: AlertSchema, recipients: Sequence[str], /) -> Awaitable[None]:
        """Deliver ``alert``.

        Args:
            alert (AlertSchema): What happened, already redacted.
            recipients (Sequence[str]): Who to tell. Never empty — the
                notifier skips the call when nobody is configured.

        Returns:
            Awaitable[None]: Completes once the alert is handed over.
        """
        ...


class AlertRecipientsProvider(Protocol):
    """Resolves who receives an alert, at the moment one is sent.

    Called only after deduplication admitted the alert, so a source that
    reads the database is queried once per e-mail, not once per error.
    ``static_recipients`` and ``admin_recipients`` of ``tempest-fastapi-sdk``
    return one.
    """

    def __call__(self) -> Awaitable[Sequence[str]]:
        """Return the current recipients.

        Returns:
            Awaitable[Sequence[str]]: The addresses; empty means "nobody",
            and the alert is dropped with a warning in the log.
        """
        ...


__all__: list[str] = ["AdminMailer", "AlertChannel", "AlertRecipientsProvider"]
