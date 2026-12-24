"""The OAuth modules raise through ``make_error``: the old SDK class is caught.

A consumer of ``tempest-fastapi-sdk`` wrote ``except
OAuthTokenRejectedException``. After the move the SDK declares that name as
a subclass of its own HTTP base and of the class here, and registers it.
The fakes below copy that shape; each test catches the refusal by the
**old** class, by the new one, and by the bases both sides promise.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest

from tempest_common.errors import TempestError, UnauthorizedError, register_error_class
from tempest_common.http import HTTPClient, RetryPolicy
from tempest_common.security.oauth import (
    GitHubOAuthClient,
    GoogleOAuthClient,
    OAuthAudienceUnverifiableError,
    OAuthError,
    OAuthProviderUnavailableError,
    OAuthTokenAudienceMismatchError,
    OAuthTokenRejectedError,
    OAuthTokens,
    OIDCProvider,
    OIDCTokenVerifier,
)
from tests.errors.test_http_bridge import FakeAppException, FakeHTTPException

TOKENS: OAuthTokens = OAuthTokens(access_token="t", token_type="Bearer")


class FakeUnauthorizedException(FakeAppException):
    """``UnauthorizedException``."""

    status_code: int = 401
    message: str = "Unauthorized"
    code: str = "UNAUTHORIZED"


class SdkOAuthError(FakeAppException, OAuthError):
    """``tempest_fastapi_sdk.api.OAuthError``."""

    status_code: int = 502
    code: str = "OAUTH_ERROR"


class SdkProviderUnavailableException(  # noqa: N818
    SdkOAuthError, OAuthProviderUnavailableError
):
    """``OAuthProviderUnavailableException``."""

    message: str = "The identity provider could not be reached"
    code: str = "OAUTH_PROVIDER_UNAVAILABLE"


class SdkTokenRejectedException(  # noqa: N818
    FakeUnauthorizedException, OAuthTokenRejectedError
):
    """``OAuthTokenRejectedException``."""

    message: str = "The identity provider rejected the presented token"
    code: str = "OAUTH_TOKEN_REJECTED"


class SdkAudienceMismatchException(  # noqa: N818
    FakeUnauthorizedException, OAuthTokenAudienceMismatchError
):
    """``OAuthTokenAudienceMismatchException``."""

    message: str = "The presented token was issued to a different application"
    code: str = "OAUTH_TOKEN_AUDIENCE_MISMATCH"


class SdkAudienceUnverifiableException(  # noqa: N818
    FakeAppException, OAuthAudienceUnverifiableError
):
    """``OAuthAudienceUnverifiableException``."""

    status_code: int = 501
    message: str = "This provider cannot verify who the token was issued to"
    code: str = "OAUTH_AUDIENCE_UNVERIFIABLE"


PAIRS: dict[type[TempestError], type[TempestError]] = {
    OAuthError: SdkOAuthError,
    OAuthProviderUnavailableError: SdkProviderUnavailableException,
    OAuthTokenRejectedError: SdkTokenRejectedException,
    OAuthTokenAudienceMismatchError: SdkAudienceMismatchException,
    OAuthAudienceUnverifiableError: SdkAudienceUnverifiableException,
}


@pytest.fixture(name="as_sdk")
def _as_sdk() -> Iterator[None]:
    """Register the SDK-shaped classes and put the registry back.

    Yields:
        None: The registration is active.
    """
    previous = {base: register_error_class(base, new) for base, new in PAIRS.items()}
    yield
    for base, old in previous.items():
        register_error_class(base, old)


def _http(status: int, body: Any) -> HTTPClient:
    """Build an HTTP client that answers every request the same way.

    Args:
        status (int): The status code.
        body (Any): The JSON body.

    Returns:
        HTTPClient: The client.
    """
    return HTTPClient(
        failure_threshold=0,
        retry_policy=RetryPolicy(max_attempts=1),
        transport=httpx.MockTransport(lambda _: httpx.Response(status, json=body)),
    )


def _oidc(http: HTTPClient, **options: Any) -> OIDCProvider:
    """Build a generic provider over ``http``.

    Args:
        http (HTTPClient): The stubbed client.
        **options (Any): Forwarded to :class:`OIDCProvider`.

    Returns:
        OIDCProvider: The provider.
    """
    return OIDCProvider(
        client_id="id",
        client_secret="secret",
        redirect_uri="https://app/cb",
        authorize_url="https://idp/authorize",
        token_url="https://idp/token",
        http_client=http,
        **options,
    )


async def _exchange_refused() -> None:
    await GoogleOAuthClient(
        client_id="id",
        client_secret="secret",
        redirect_uri="https://app/cb",
        http_client=_http(400, {"error": "invalid_grant"}),
    ).exchange_code("bad")


async def _introspection_down() -> None:
    provider = _oidc(_http(503, {}), introspection_url="https://idp/introspect")
    await provider.verify_token_audience(TOKENS)


async def _key_set_down() -> None:
    verifier = OIDCTokenVerifier(
        "https://idp", "https://idp/certs", http_client=_http(503, {})
    )
    header = "eyJhbGciOiJSUzI1NiIsImtpZCI6ImsxIn0"
    await verifier.verify(f"{header}.e30.c2ln", accepted_audiences=["id"])


async def _token_inactive() -> None:
    provider = _oidc(
        _http(200, {"active": False}), introspection_url="https://idp/introspect"
    )
    await provider.verify_token_audience(TOKENS)


async def _not_a_jwt() -> None:
    verifier = OIDCTokenVerifier(
        "https://idp", "https://idp/certs", http_client=_http(200, {})
    )
    await verifier.verify("x", accepted_audiences=["id"])


async def _another_app() -> None:
    await GitHubOAuthClient(
        client_id="id",
        client_secret="secret",
        redirect_uri="https://app/cb",
        http_client=_http(404, {}),
    ).verify_token_audience(TOKENS)


async def _nothing_to_ask() -> None:
    await _oidc(_http(200, {})).verify_token_audience(TOKENS)


RAISE_SITES: list[Any] = [
    pytest.param(_exchange_refused, OAuthError, 502, id="exchange"),
    pytest.param(
        _introspection_down, OAuthProviderUnavailableError, 502, id="introspection"
    ),
    pytest.param(_key_set_down, OAuthProviderUnavailableError, 502, id="key-set"),
    pytest.param(_token_inactive, OAuthTokenRejectedError, 401, id="inactive"),
    pytest.param(_not_a_jwt, OAuthTokenRejectedError, 401, id="not-a-jwt"),
    pytest.param(_another_app, OAuthTokenAudienceMismatchError, 401, id="mismatch"),
    pytest.param(
        _nothing_to_ask, OAuthAudienceUnverifiableError, 501, id="unverifiable"
    ),
]


@pytest.mark.parametrize(("drive", "error_class", "status"), RAISE_SITES)
class TestRaiseSites:
    """Every refusal, with and without a web layer registered."""

    async def test_alone_it_is_the_framework_free_class(
        self,
        drive: Callable[[], Any],
        error_class: type[TempestError],
        status: int,
    ) -> None:
        with pytest.raises(error_class) as caught:
            await drive()
        assert type(caught.value) is error_class
        assert caught.value.status_code == status

    @pytest.mark.usefixtures("as_sdk")
    async def test_registered_the_old_class_catches_it(
        self,
        drive: Callable[[], Any],
        error_class: type[TempestError],
        status: int,
    ) -> None:
        with pytest.raises(PAIRS[error_class]) as caught:
            await drive()
        assert isinstance(caught.value, FakeHTTPException)
        assert isinstance(caught.value, error_class)
        assert (caught.value.status_code, caught.value.code) == (
            status,
            error_class.code,
        )


def test_the_hierarchy_consumers_rely_on() -> None:
    """``except OAuthError`` covers the outage; a refusal is a ``401``."""
    assert issubclass(OAuthProviderUnavailableError, OAuthError)
    assert issubclass(OAuthTokenRejectedError, UnauthorizedError)
    assert issubclass(OAuthTokenAudienceMismatchError, UnauthorizedError)
    assert not issubclass(OAuthTokenRejectedError, OAuthError)
