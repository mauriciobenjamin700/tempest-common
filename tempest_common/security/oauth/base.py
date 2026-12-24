"""Value objects, protocols and shared checks of the OAuth2 / OIDC clients.

Copied from ``tempest_fastapi_sdk.api._oauth_base`` (1.9.0).
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from tempest_common.errors import make_error
from tempest_common.security.oauth.errors import (
    OAuthAudienceUnverifiableError,
    OAuthError,
    OAuthTokenAudienceMismatchError,
)

if TYPE_CHECKING:
    import httpx


def _assert_audience(
    payload: Mapping[str, Any],
    *,
    accepted: Iterable[str],
    details: dict[str, Any],
) -> None:
    """Compare the audience claims in ``payload`` with our client ids.

    Reads ``aud``, ``azp`` and ``client_id`` together and accepts when
    any of them is one of ``accepted``. The three spellings cover
    Google's tokeninfo, RFC 7662 introspection and a Keycloak access
    token between them — the last one puts the resource it addresses in
    ``aud`` (usually ``"account"``) and names the client in ``azp``, so
    comparing ``aud`` alone would refuse every legitimate token.

    Shared by the tokeninfo path of the provider clients and by
    :class:`~tempest_common.security.oauth.OIDCTokenVerifier`,
    so both refuse under exactly the same rule.

    Args:
        payload (Mapping[str, Any]): The introspection response or the
            verified token claims.
        accepted (Iterable[str]): The client ids this application
            answers to. Empty strings are ignored.
        details (dict[str, Any]): Context attached to the raised
            exception.

    Raises:
        OAuthAudienceUnverifiableError: When no client id is
            configured at all. There is nothing to compare against,
            and comparing against the empty string would refuse every
            token — or, worse, match a provider that echoes an empty
            claim. A client built for ``fetch_user`` alone lands here,
            which is the correct answer: wire the ids before opening
            the token-in-hand route.
        OAuthTokenAudienceMismatchError: When none of the audience
            claims is one of ours.
    """
    accepted_ids = {value for value in accepted if value}
    if not accepted_ids:
        raise make_error(
            OAuthAudienceUnverifiableError,
            details={**details, "reason": "no client id"},
        )
    audiences: set[str] = set()
    for key in ("aud", "azp", "client_id"):
        value = payload.get(key)
        if isinstance(value, list):
            audiences.update(str(item) for item in value)
        elif value:
            audiences.add(str(value))
    if not audiences & accepted_ids:
        raise make_error(OAuthTokenAudienceMismatchError, details=details)


def _json_object(
    response: httpx.Response, *, call: str, provider: str
) -> dict[str, Any]:
    """Read a provider's ``2xx`` answer as a JSON object.

    Args:
        response (httpx.Response): The answer.
        call (str): Which call it answers, for the message.
        provider (str): Provider key, for the details.

    Returns:
        dict[str, Any]: The decoded object.

    Raises:
        OAuthError: When the body is not JSON, or not an object.
    """
    try:
        payload: object = response.json()
    except ValueError as error:
        raise make_error(
            OAuthError,
            f"{call} did not answer JSON",
            details={"provider": provider},
        ) from error
    if not isinstance(payload, dict):
        raise make_error(
            OAuthError,
            f"{call} did not answer a JSON object",
            details={"provider": provider},
        )
    return payload


def _subject(value: object, *, provider: str) -> str:
    """Read the provider's stable user id.

    ``str(None)`` is a perfectly good dictionary key, so a ``null`` id
    stringified would sign every such answer in to one shared account.

    Args:
        value (object): The raw claim.
        provider (str): Provider key, for the details.

    Returns:
        str: The id as text.

    Raises:
        OAuthError: When it is missing, ``null``, empty, or neither text
            nor an integer.
    """
    if isinstance(value, bool) or not isinstance(value, (str, int)) or value == "":
        raise make_error(
            OAuthError,
            "userinfo returned no user id",
            details={"provider": provider},
        )
    return str(value)


def _as_bool(value: Any) -> bool | None:
    """Normalize an OIDC boolean claim that may arrive as a string.

    Some IdPs serialize ``email_verified`` as ``"true"`` / ``"false"``
    rather than a JSON boolean. An unrecognized value returns ``None``
    (unknown) rather than ``False``, so a caller cannot mistake "the
    provider did not say" for "the provider said no".

    Args:
        value (Any): The raw claim value.

    Returns:
        bool | None: The parsed flag, or ``None`` when absent/unparseable.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    return None


@dataclass(slots=True)
class OAuthUser:
    """Normalized user identity returned by every provider.

    Different IdPs use different field names (``sub`` vs ``id``,
    ``picture`` vs ``avatar_url``, ``name`` vs ``login``). This
    dataclass is the single shape the rest of the application sees.

    Attributes:
        provider (str): Provider key (``"google"``, ``"github"``,
            ``"oidc:auth0"`` …). Useful when multiple providers
            feed the same user table.
        subject (str): Stable per-provider user id. Combine with
            ``provider`` for a globally-unique key.
        email (str | None): The email the provider returned, if any.
            Some IdPs gate this behind extra scopes. **Not necessarily
            verified** — check ``email_verified`` before trusting it.
        email_verified (bool | None): Whether the provider states it has
            verified ``email``. ``None`` means the provider said nothing
            either way, which is not the same as ``True``.
        name (str | None): Human-readable display name.
        picture (str | None): Avatar / profile picture URL.
        raw (dict[str, Any]): Full provider payload for advanced
            cases (custom claims, role mappings).
    """

    provider: str
    subject: str
    email: str | None = None
    email_verified: bool | None = None
    name: str | None = None
    picture: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class OAuthTokens:
    """Tokens returned by the IdP after the authorization-code exchange.

    Every field that holds a token, ``raw`` included, is left out of the
    ``repr``, which is what a log line and an error tracker print.

    Attributes:
        access_token (str): Bearer token to call provider APIs.
        token_type (str): Usually ``"Bearer"``.
        refresh_token (str | None): Refresh token when offline
            access was requested.
        id_token (str | None): OIDC id token (JWT). Present on
            OIDC flows, absent on plain OAuth2.
        expires_in (int | None): Lifetime of ``access_token`` in
            seconds.
        scope (str | None): Space-separated scopes granted.
        raw (dict[str, Any]): Full token-endpoint response.
    """

    access_token: str = field(repr=False)
    token_type: str
    refresh_token: str | None = field(default=None, repr=False)
    id_token: str | None = field(default=None, repr=False)
    expires_in: int | None = None
    scope: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


def generate_oauth_state(n_bytes: int = 32) -> str:
    """Mint a CSRF-grade ``state`` for the authorize URL.

    The state ties the inbound callback to the originating
    session — store it server-side (or in a signed cookie) before
    redirecting, then compare on callback. Any mismatch means a
    forged redirect; reject with 400.

    Args:
        n_bytes (int): Entropy bytes. Default 32.

    Returns:
        str: URL-safe random token.
    """
    return secrets.token_urlsafe(n_bytes)


@runtime_checkable
class OAuthClient(Protocol):
    """The three calls a redirect login makes on a provider.

    Every client in this package satisfies it, and so does anything else
    that speaks the same three moves — which is the point: a login route
    resolves the provider against a mapping the application registered
    (``tempest-fastapi-sdk``'s ``make_auth_router`` does), so a provider
    this package does not ship, or a stub that never touches the network
    in tests, is wired the same way Google is. Naming the shape as a protocol keeps
    ``_BaseOAuthClient`` private without forcing consumers to subclass
    it.

    Attributes:
        provider_name (str): Key this client answers to. Stored on
            every linked-identity row, so changing it after accounts
            exist orphans them.
    """

    provider_name: str

    def build_authorize_url(self, *, state: str, **extra: str) -> str:
        """Render the URL the browser must be redirected to.

        Args:
            state (str): CSRF state to echo back on the callback.
            **extra (str): Extra query parameters.

        Returns:
            str: The provider's authorize URL.
        """
        ...

    async def exchange_code(self, code: str, /) -> OAuthTokens:
        """Swap an authorization code for tokens.

        Args:
            code (str): The ``code`` query parameter from the callback.

        Returns:
            OAuthTokens: The provider's token bundle.
        """
        ...

    async def fetch_user(self, tokens: OAuthTokens, /) -> OAuthUser:
        """Resolve tokens to a normalized identity.

        Args:
            tokens (OAuthTokens): The bundle from
                :meth:`exchange_code`.

        Returns:
            OAuthUser: The normalized identity.
        """
        ...


@runtime_checkable
class OAuthAudienceVerifier(Protocol):
    """The extra call a token-in-hand endpoint makes on a provider.

    Deliberately **not** part of :class:`OAuthClient`: the redirect flow
    exchanges a code this service asked for, so it already knows the
    token is its own and needs none of this. Only a route where the token
    is handed to us by whoever is calling
    (``POST /auth/oauth/{provider}/token`` in ``tempest-fastapi-sdk``) has
    to ask who the token was minted for.

    Keeping it separate also means a client without the call still
    satisfies :class:`OAuthClient`; it just cannot be used with the
    token-in-hand route, which must refuse with
    :class:`~tempest_common.security.oauth.OAuthAudienceUnverifiableError`
    instead of trusting it.
    """

    async def verify_token_audience(self, tokens: OAuthTokens, /) -> None:
        """Assert the token was issued to *this* application.

        Args:
            tokens (OAuthTokens): The bundle the caller presented.

        Raises:
            OAuthTokenAudienceMismatchError: When the provider says
                the token belongs to another ``client_id``.
            OAuthTokenRejectedError: When the provider rejects the
                token outright.
        """
        ...
