"""Bound a connection's lifetime to the ``exp`` of the token that opened it.

The handshake is a WebSocket's (or an event stream's) only authentication
step. Without a bound, a socket opened with a short-lived access token stays
authenticated for as long as its heartbeat is answered — hours after the
token expired, and after the account's sessions were revoked. Read the
``exp`` claim of the bearer you already **accepted** and close the socket at
that instant, which is the moment a fresh handshake with the same token
would be refused.

The claim is read **without checking the signature** on purpose: the caller
has just verified it, and this module must not need the ``[jwt]`` extra or
know the key. Never use it to decide whether a token is valid -- that is
:meth:`~tempest_common.security.JWTUtils.decode`. A bearer that is not a JWT
(an opaque token checked against a store) has no ``exp`` to read, and its
connection keeps the handshake-only behaviour.

Copied from ``tempest_fastapi_sdk.websockets._token_lifetime`` (1.9.0) with
the same function names.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import time

_JWT_SEGMENTS: int = 3
"""Number of dot-separated segments in a compact JWS."""


def unverified_jwt_expiry(token: str) -> float | None:
    """Return the ``exp`` claim of ``token`` as a Unix timestamp.

    Args:
        token (str): A bearer whose signature was already verified.

    Returns:
        float | None: The expiry, or ``None`` when ``token`` is not a
        compact JWT or carries no numeric ``exp``.
    """
    segments = token.split(".")
    if len(segments) != _JWT_SEGMENTS:
        return None
    body = segments[1]
    try:
        decoded = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        payload = json.loads(decoded)
    except (ValueError, binascii.Error):
        return None
    if not isinstance(payload, dict):
        return None
    expiry = payload.get("exp")
    if isinstance(expiry, bool) or not isinstance(expiry, int | float):
        return None
    return float(expiry)


def token_deadline(token: str | None) -> float | None:
    """Return the event-loop time at which ``token`` expires.

    Args:
        token (str | None): The accepted bearer, or ``None`` for a guest.

    Returns:
        float | None: A deadline for :func:`asyncio.timeout_at`, or
        ``None`` when the token carries no ``exp``.
    """
    if token is None:
        return None
    expiry = unverified_jwt_expiry(token)
    if expiry is None:
        return None
    return asyncio.get_running_loop().time() + (expiry - time.time())


__all__: list[str] = ["token_deadline", "unverified_jwt_expiry"]
