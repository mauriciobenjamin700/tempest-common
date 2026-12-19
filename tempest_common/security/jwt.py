"""JWT encode/decode helpers backed by PyJWT.

Needs the ``[jwt]`` extra (``tempest-fastapi-sdk[auth]`` brings it too).
``jwt`` is imported inside the methods, so ``import tempest_common.security``
keeps working without it -- :class:`JWTUtils` raises :class:`ImportError` on
instantiation instead.

Copied from ``tempest_fastapi_sdk.utils.jwt`` (1.3.3) with the same public
name; the refusals are :class:`~tempest_common.security.InvalidTokenError`
and :class:`~tempest_common.security.ExpiredTokenError`, built through
:func:`tempest_common.errors.make_error`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Final

from tempest_common.errors.factories import make_error
from tempest_common.security.errors import ExpiredTokenError, InvalidTokenError

_MISSING_PYJWT_MESSAGE: Final[str] = (
    "JWTUtils requires PyJWT: install tempest-common[jwt] "
    "(tempest-fastapi-sdk[auth] brings it too)."
)
"""``ImportError`` message raised when ``PyJWT`` is not installed.

It names both extras that carry ``PyJWT``: ``tempest-common[jwt]`` and
``tempest-fastapi-sdk[auth]``, which re-exports these same objects.
"""


class JWTUtils:
    """Encode and decode JWTs using a shared secret.

    Every token gets an ``iat`` (issued-at) and ``exp`` (expiry)
    claim populated automatically; the caller is responsible for the
    rest (``sub``, custom claims, etc.). When the helper is created
    with ``issuer=``, the ``iss`` claim is also added on encode and
    verified on decode.

    Attributes:
        algorithm (str): The JWT signing algorithm.
        default_ttl (timedelta): Default expiration applied on
            :meth:`encode` when ``ttl`` is not provided.
    """

    def __init__(
        self,
        secret: str,
        *,
        algorithm: str = "HS256",
        default_ttl: timedelta = timedelta(hours=1),
        issuer: str | None = None,
    ) -> None:
        """Initialize.

        Args:
            secret (str): The signing key (HMAC) or private key (RSA/EC).
            algorithm (str): JWT algorithm. Defaults to ``"HS256"``.
                Use ``"RS256"`` / ``"ES256"`` for asymmetric setups.
            default_ttl (timedelta): TTL applied by :meth:`encode` when
                the caller doesn't pass one. Defaults to 1 hour.
            issuer (str | None): Value for the ``iss`` claim. When set,
                :meth:`decode` rejects tokens whose ``iss`` doesn't
                match (i.e. domain-level isolation).

        Raises:
            ImportError: When ``PyJWT`` is not installed (the ``[jwt]``
                extra).
        """
        try:
            import jwt  # noqa: F401
        except ImportError as exc:
            raise ImportError(_MISSING_PYJWT_MESSAGE) from exc
        self._secret: str = secret
        self.algorithm: str = algorithm
        self.default_ttl: timedelta = default_ttl
        self._issuer: str | None = issuer

    def encode(
        self,
        payload: dict[str, Any],
        *,
        ttl: timedelta | None = None,
    ) -> str:
        """Encode ``payload`` as a signed JWT.

        Args:
            payload (dict[str, Any]): Claims to include. Typically
                contains a stable subject (``"sub": "<user-id>"``).
            ttl (timedelta | None): Override :attr:`default_ttl` for
                this call (e.g. shorter for password-reset tokens). Only
                ``None`` falls back to the default: ``timedelta(0)``
                yields ``exp == iat``, a token :meth:`decode` already
                refuses as expired.

        Returns:
            str: The compact-serialized JWT.
        """
        import jwt

        resolved_ttl: timedelta = ttl if ttl is not None else self.default_ttl
        now = datetime.now(UTC)
        claims: dict[str, Any] = {
            **payload,
            "iat": int(now.timestamp()),
            "exp": int((now + resolved_ttl).timestamp()),
        }
        if self._issuer is not None:
            claims.setdefault("iss", self._issuer)
        return jwt.encode(claims, self._secret, algorithm=self.algorithm)

    def decode(self, token: str) -> dict[str, Any]:
        """Decode and verify a JWT.

        Args:
            token (str): The token to decode.

        Returns:
            dict[str, Any]: The decoded claims.

        Raises:
            ExpiredTokenError: When the ``exp`` claim is past.
            InvalidTokenError: For every other validation failure (bad
                signature, wrong issuer, missing claim, malformed
                payload, etc.).
        """
        import jwt

        try:
            decoded: dict[str, Any] = jwt.decode(
                token,
                self._secret,
                algorithms=[self.algorithm],
                issuer=self._issuer,
            )
            return decoded
        except jwt.ExpiredSignatureError as exc:
            raise make_error(ExpiredTokenError) from exc
        except jwt.InvalidTokenError as exc:
            raise make_error(InvalidTokenError) from exc

    def decode_or_none(self, token: str) -> dict[str, Any] | None:
        """Decode and verify a JWT, returning ``None`` on failure.

        Convenience wrapper for opportunistic decoding (e.g. soft
        auth that downgrades the user to anonymous when the token
        is missing/bad).

        Args:
            token (str): The token to decode.

        Returns:
            dict[str, Any] | None: The decoded claims, or ``None``
            when the token is invalid or expired.
        """
        try:
            return self.decode(token)
        except (InvalidTokenError, ExpiredTokenError):
            return None


__all__: list[str] = [
    "JWTUtils",
]
