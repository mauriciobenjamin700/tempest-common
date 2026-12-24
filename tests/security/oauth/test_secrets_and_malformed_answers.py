"""What a provider client must not leak, and what a broken answer turns into.

Two defects came with the code moved from ``tempest-fastapi-sdk`` 1.9.0:

* Google's audience check sent the access token in the query string, and
  ``httpx`` logs every URL at ``INFO`` -- the bearer token of the person
  signing in ended up in the service's log. ``OAuthTokens`` printed all of
  its tokens in its ``repr``.
* A ``200`` that is not a token bundle or not a user profile was a
  ``KeyError`` or a ``JSONDecodeError`` instead of the documented
  ``OAuthError``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from urllib.parse import parse_qs

import httpx
import pytest

from tempest_common.http import HTTPClient, RetryPolicy
from tempest_common.security.oauth import (
    GitHubOAuthClient,
    GoogleOAuthClient,
    OAuthError,
    OAuthTokens,
    OIDCProvider,
)

SECRET: str = "ya29.the-bearer-token"


def _http(handler: Callable[[httpx.Request], httpx.Response]) -> HTTPClient:
    """Build an HTTP client answered by ``handler``.

    Args:
        handler (Callable[[httpx.Request], httpx.Response]): The provider.

    Returns:
        HTTPClient: The client, without retries.
    """
    return HTTPClient(
        failure_threshold=0,
        retry_policy=RetryPolicy(max_attempts=1),
        transport=httpx.MockTransport(handler),
    )


def _google(handler: Callable[[httpx.Request], httpx.Response]) -> GoogleOAuthClient:
    """Build a Google client answered by ``handler``.

    Args:
        handler (Callable[[httpx.Request], httpx.Response]): The provider.

    Returns:
        GoogleOAuthClient: The client.
    """
    return GoogleOAuthClient(
        client_id="id",
        client_secret="client-secret",
        redirect_uri="https://app/cb",
        http_client=_http(handler),
    )


class TestTheTokenIsNotLogged:
    """The audience check leaves the bearer token out of the URL."""

    async def test_google_reads_the_token_from_the_body(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json={"aud": "id"})

        with caplog.at_level(logging.DEBUG):
            await _google(handler).verify_token_audience(
                OAuthTokens(access_token=SECRET, token_type="Bearer")
            )

        (request,) = seen
        assert (request.method, str(request.url)) == (
            "POST",
            "https://oauth2.googleapis.com/tokeninfo",
        )
        assert parse_qs(request.content.decode()) == {"access_token": [SECRET]}
        assert "tokeninfo" in caplog.text
        assert SECRET not in caplog.text


class TestTheTokensAreNotInTheRepr:
    """``repr`` is what a log line and an error tracker print."""

    def test_repr_hides_every_token_and_the_raw_answer(self) -> None:
        tokens = OAuthTokens(
            access_token=SECRET,
            token_type="Bearer",
            refresh_token="refresh-secret",
            id_token="id-token-secret",
            expires_in=3600,
            scope="openid",
            raw={"access_token": SECRET, "refresh_token": "refresh-secret"},
        )
        assert repr(tokens) == (
            "OAuthTokens(token_type='Bearer', expires_in=3600, scope='openid')"
        )
        assert tokens.raw["access_token"] == SECRET

    def test_the_clients_do_not_print_the_secret(self) -> None:
        client = _google(lambda _: httpx.Response(200))
        assert "client-secret" not in repr(client)


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(
            httpx.Response(200, json={"error": "bad_verification_code"}),
            id="error-with-200",
        ),
        pytest.param(httpx.Response(200, json=["x"]), id="not-an-object"),
        pytest.param(httpx.Response(200, json={"access_token": ""}), id="empty-token"),
        pytest.param(httpx.Response(200, json={"access_token": 7}), id="not-text"),
        pytest.param(httpx.Response(200, text="<html>"), id="not-json"),
    ],
)
async def test_an_exchange_without_a_token_is_an_oauth_error(
    answer: httpx.Response,
) -> None:
    client = GitHubOAuthClient(
        client_id="id",
        client_secret="client-secret",
        redirect_uri="https://app/cb",
        http_client=_http(lambda _: answer),
    )
    with pytest.raises(OAuthError, match="token exchange") as caught:
        await client.exchange_code("used-code")
    assert caught.value.status_code == 502


async def test_the_refusal_carries_only_the_error_code() -> None:
    """A malformed bundle may hold a token under another key: it stays out."""
    answer = {"error": "bad_verification_code", "id_token": "id-token-secret"}
    client = _google(lambda _: httpx.Response(200, json=answer))
    with pytest.raises(OAuthError) as caught:
        await client.exchange_code("used-code")
    assert caught.value.details == {
        "provider": "google",
        "error": "bad_verification_code",
    }


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(httpx.Response(200, json={"email": "a@b.c"}), id="no-subject"),
        pytest.param(httpx.Response(200, json={"sub": None}), id="null-subject"),
        pytest.param(httpx.Response(200, json={"sub": ""}), id="empty-subject"),
        pytest.param(httpx.Response(200, json=[1]), id="not-an-object"),
        pytest.param(httpx.Response(200, text="<html>"), id="not-json"),
    ],
)
async def test_a_profile_without_a_subject_is_an_oauth_error(
    answer: httpx.Response,
) -> None:
    """``str(None)`` as a subject would give every broken answer one account."""
    tokens = OAuthTokens(access_token=SECRET, token_type="Bearer")
    oidc = OIDCProvider(
        client_id="id",
        client_secret="client-secret",
        redirect_uri="https://app/cb",
        authorize_url="https://idp/authorize",
        token_url="https://idp/token",
        userinfo_url="https://idp/userinfo",
        http_client=_http(lambda _: answer),
    )
    for client in (_google(lambda _: answer), oidc):
        with pytest.raises(OAuthError, match="userinfo"):
            await client.fetch_user(tokens)
