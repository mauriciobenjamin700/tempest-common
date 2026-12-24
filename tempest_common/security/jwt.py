"""JWT encode/decode helpers backed by PyJWT.

:class:`JWTUtils` takes the key when it is built. :class:`DeferredJWTUtils`
takes it later, through :meth:`~DeferredJWTUtils.bind`, for a service whose
key comes from the database or a vault once the application starts.

Needs the ``[jwt]`` extra (``tempest-fastapi-sdk[auth]`` brings it too).
``jwt`` is imported inside the methods, so ``import tempest_common.security``
keeps working without it -- :class:`JWTUtils` raises :class:`ImportError` on
instantiation instead.

:class:`JWTUtils` was copied from ``tempest_fastapi_sdk.utils.jwt`` (1.3.3)
with the same public name; the refusals are
:class:`~tempest_common.security.InvalidTokenError` and
:class:`~tempest_common.security.ExpiredTokenError`, built through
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
        self._configure(algorithm=algorithm, default_ttl=default_ttl, issuer=issuer)
        self._secret: str = secret

    def _configure(
        self,
        *,
        algorithm: str,
        default_ttl: timedelta,
        issuer: str | None,
    ) -> None:
        """Set everything but the key, after checking that PyJWT is there.

        Args:
            algorithm (str): JWT algorithm.
            default_ttl (timedelta): TTL :meth:`encode` applies by default.
            issuer (str | None): Value for the ``iss`` claim.

        Raises:
            ImportError: When ``PyJWT`` is not installed.
        """
        try:
            import jwt  # noqa: F401
        except ImportError as exc:
            raise ImportError(_MISSING_PYJWT_MESSAGE) from exc
        self.algorithm: str = algorithm
        self.default_ttl: timedelta = default_ttl
        self._issuer: str | None = issuer

    def _signing_key(self) -> str:
        """Return the key :meth:`encode` and :meth:`decode` use.

        Returns:
            str: The key given at construction.
        """
        return self._secret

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

        key: str = self._signing_key()
        resolved_ttl: timedelta = ttl if ttl is not None else self.default_ttl
        now = datetime.now(UTC)
        claims: dict[str, Any] = {
            **payload,
            "iat": int(now.timestamp()),
            "exp": int((now + resolved_ttl).timestamp()),
        }
        if self._issuer is not None:
            claims.setdefault("iss", self._issuer)
        return jwt.encode(claims, key, algorithm=self.algorithm)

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

        key: str = self._signing_key()
        try:
            decoded: dict[str, Any] = jwt.decode(
                token,
                key,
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


_UNBOUND_MESSAGE: Final[str] = (
    "DeferredJWTUtils has no signing key yet: call bind(secret) before the "
    "application serves requests"
)
"""``RuntimeError`` message of an :meth:`~JWTUtils.encode` before the bind."""


class DeferredJWTUtils(JWTUtils):
    """A :class:`JWTUtils` whose signing key arrives after construction.

    A router captures the instance while the application is being assembled,
    before the database (or the vault) that holds the key can be read. Build
    this one there and call :meth:`bind` from the startup code::

        tokens = DeferredJWTUtils(issuer="orders")
        app.include_router(make_login_router(tokens))

        async def startup() -> None:
            tokens.bind(await load_signing_key())

    Until :meth:`bind` runs no token is issued or accepted: :meth:`encode`
    and :meth:`decode` raise :class:`RuntimeError`, and
    :meth:`decode_or_none` returns ``None``. The key is read on every call,
    so whoever captured the instance earlier sees it.
    """

    def __init__(
        self,
        *,
        algorithm: str = "HS256",
        default_ttl: timedelta = timedelta(hours=1),
        issuer: str | None = None,
    ) -> None:
        """Initialize without a key.

        Args:
            algorithm (str): JWT algorithm, as in :class:`JWTUtils`.
            default_ttl (timedelta): TTL :meth:`encode` applies by default.
            issuer (str | None): Value for the ``iss`` claim.

        Raises:
            ImportError: When ``PyJWT`` is not installed (the ``[jwt]``
                extra).
        """
        self._configure(algorithm=algorithm, default_ttl=default_ttl, issuer=issuer)
        self._bound_secret: str | None = None

    @property
    def is_bound(self) -> bool:
        """Whether :meth:`bind` already gave the instance a key.

        Returns:
            bool: ``True`` after the first :meth:`bind`.
        """
        return self._bound_secret is not None

    def bind(self, secret: str) -> None:
        """Give the instance its signing key.

        Binding again replaces the key: tokens signed with the previous one
        stop verifying.

        Args:
            secret (str): The signing key, as :class:`JWTUtils` takes it.

        Raises:
            ValueError: When ``secret`` is empty or only whitespace, so a
                missing configuration stops the boot instead of failing the
                first login.
        """
        if not secret.strip():
            raise ValueError("the signing key must not be empty")
        self._bound_secret = secret

    def _signing_key(self) -> str:
        """Return the bound key.

        Returns:
            str: The key given to :meth:`bind`.

        Raises:
            RuntimeError: Before the first :meth:`bind`.
        """
        if self._bound_secret is None:
            raise RuntimeError(_UNBOUND_MESSAGE)
        return self._bound_secret

    def decode_or_none(self, token: str) -> dict[str, Any] | None:
        """Decode and verify a JWT, returning ``None`` on failure.

        Args:
            token (str): The token to decode.

        Returns:
            dict[str, Any] | None: The decoded claims, or ``None`` when the
            token is invalid or expired, or when no key was bound yet.
        """
        if not self.is_bound:
            return None
        return super().decode_or_none(token)


__all__: list[str] = [
    "DeferredJWTUtils",
    "JWTUtils",
]
