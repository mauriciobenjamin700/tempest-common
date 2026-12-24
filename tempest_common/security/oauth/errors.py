"""Framework-free errors raised by :mod:`tempest_common.security.oauth`.

Each class mirrors one ``tempest-fastapi-sdk`` exception (its HTTP status,
``code`` and default message) without inheriting from any web framework:

* :class:`OAuthError` -- ``OAuthError``, ``502`` ``OAUTH_ERROR``;
* :class:`OAuthProviderUnavailableError` --
  ``OAuthProviderUnavailableException``, ``502``
  ``OAUTH_PROVIDER_UNAVAILABLE``;
* :class:`OAuthTokenRejectedError` -- ``OAuthTokenRejectedException``,
  ``401`` ``OAUTH_TOKEN_REJECTED``;
* :class:`OAuthTokenAudienceMismatchError` --
  ``OAuthTokenAudienceMismatchException``, ``401``
  ``OAUTH_TOKEN_AUDIENCE_MISMATCH``;
* :class:`OAuthAudienceUnverifiableError` --
  ``OAuthAudienceUnverifiableException``, ``501``
  ``OAUTH_AUDIENCE_UNVERIFIABLE``.

Modules in this package never raise these classes directly: they call
:func:`tempest_common.errors.make_error`, so a web layer that registers its
own subclass (:func:`tempest_common.errors.register_error_class`) receives
that subclass instead, and ``except OAuthTokenRejectedError`` still catches
it.
"""

from __future__ import annotations

from tempest_common.errors.base import TempestError, UnauthorizedError


class OAuthError(TempestError):
    """Raised when an OAuth exchange fails (``502``) -- wraps the IdP message."""

    status_code: int = 502
    code: str = "OAUTH_ERROR"


class OAuthProviderUnavailableError(OAuthError):
    """Raised when the IdP cannot answer whether a token is valid (``502``).

    The failure of token verification that is **not** the caller's fault: the
    realm is unreachable, answered with an error status, or served something
    that is not a usable JWK Set or introspection response.
    ``details["reason"]`` names which call failed. It answers ``502`` because
    retrying later can succeed -- unlike a token signed by a key nobody
    published, which is refused with :class:`OAuthTokenRejectedError`
    (``401``) since retrying the same value can never work.

    Subclasses :class:`OAuthError`, so ``except OAuthError`` keeps catching
    every provider-side failure.
    """

    message: str = "The identity provider could not be reached"
    code: str = "OAUTH_PROVIDER_UNAVAILABLE"


class OAuthTokenRejectedError(UnauthorizedError):
    """Raised when the provider refuses the token the client presented (``401``).

    The redirect flow never hits this: it never sees a token it did not mint
    itself. Expired, revoked, or simply invented -- the provider is the
    authority and it said no, so the client's next step is to sign in again,
    not to retry with the same value.
    """

    message: str = "The identity provider rejected the presented token"
    code: str = "OAUTH_TOKEN_REJECTED"


class OAuthTokenAudienceMismatchError(UnauthorizedError):
    """Raised when the presented token was issued to a different app (``401``).

    A provider's userinfo endpoint answers *whose* token this is, never *who
    it was minted for* -- so any app that got the victim through a consent
    screen holds a token that resolves to the victim's profile, and accepting
    it would hand over the victim's session. Comparing the token's audience
    against our own ``client_id`` is what closes that.

    Never raised by the redirect flow, whose token this service exchanged
    itself.
    """

    message: str = "The presented token was issued to a different application"
    code: str = "OAUTH_TOKEN_AUDIENCE_MISMATCH"


class OAuthAudienceUnverifiableError(TempestError):
    """Raised when the client cannot check a token's audience (``501``).

    Refusing is the only safe answer: without the audience check, a token
    minted for any other application would be accepted (see
    :class:`OAuthTokenAudienceMismatchError`).

    It is a wiring fault, not a caller mistake -- hence ``501`` and not
    ``4xx``. Fix it by giving
    :class:`~tempest_common.security.oauth.OIDCProvider` a ``token_verifier``
    or an RFC 7662 ``introspection_url``, pointing a client at a
    Google-shaped ``tokeninfo_url``, or by overriding
    ``verify_token_audience`` with whatever the provider does offer.
    """

    status_code: int = 501
    message: str = "This provider cannot verify who the token was issued to"
    code: str = "OAUTH_AUDIENCE_UNVERIFIABLE"


__all__: list[str] = [
    "OAuthAudienceUnverifiableError",
    "OAuthError",
    "OAuthProviderUnavailableError",
    "OAuthTokenAudienceMismatchError",
    "OAuthTokenRejectedError",
]
