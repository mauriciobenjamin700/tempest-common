"""The error :mod:`tempest_common.email` raises when the transport fails.

:class:`EmailDeliveryError` copies ``tempest-fastapi-sdk``'s
``EmailDeliveryException`` (``503`` ``EMAIL_UNAVAILABLE`` and its default
message) without inheriting from any framework. :class:`EmailUtils` builds it
through :func:`tempest_common.errors.make_error`, so a web layer that
registers its own subclass (:func:`tempest_common.errors.register_error_class`)
gets that subclass, and ``except EmailDeliveryError`` still catches it.

A mailer built with ``enabled=False`` raises
:class:`~tempest_common.storage.IntegrationDisabledError` instead, the error
every switched-off integration shares.
"""

from __future__ import annotations

from tempest_common.errors import TempestError


class EmailDeliveryError(TempestError):
    """Raised when the SMTP server could not take a message (``503``).

    :meth:`~tempest_common.email.EmailUtils.send` raises it for every
    transport failure: the host does not resolve, the connection is refused
    or times out, the TLS handshake fails, the server rejects the login, or
    it refuses the message. ``details`` is empty on purpose: the host, the
    port and the recipient are server-side facts, logged once by the mailer.
    """

    status_code: int = 503
    message: str = "The e-mail server could not be reached; try again later"
    code: str = "EMAIL_UNAVAILABLE"


__all__: list[str] = ["EmailDeliveryError"]
