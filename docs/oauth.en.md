---
description: "Sign in with Google, GitHub or any OIDC with no web framework: GoogleOAuthClient, GitHubOAuthClient, OIDCProvider and offline verification of a realm's token with OIDCTokenVerifier."
---

# OAuth and OIDC

"Sign in with Google" has three steps with the provider: send the user there,
swap the `code` that comes back for tokens, and find out who the person is.
The clients on this page do all three and end in the same identity,
`OAuthUser`. Storing the user, issuing your session and writing the cookie is
your service's decision; in FastAPI, the `make_auth_router` of
[tempest-fastapi-sdk](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/)
does that on top of these clients.

## Installation

The clients only use `httpx`, already in the base install. Only
`OIDCTokenVerifier` needs the extra:

```bash
uv add "tempest-common[oauth]"  # PyJWT + cryptography, for OIDCTokenVerifier
```

## Sending the user to the provider

```python
from urllib.parse import parse_qs, urlsplit

from tempest_common.security.oauth import GoogleOAuthClient, generate_oauth_state

google: GoogleOAuthClient = GoogleOAuthClient(
    client_id="123.apps.googleusercontent.com",
    client_secret="console-secret",
    redirect_uri="https://api.example.com/auth/google/callback",
)

state: str = generate_oauth_state()
url: str = google.build_authorize_url(state=state, prompt="select_account")

query: dict[str, list[str]] = parse_qs(urlsplit(url).query)
print(urlsplit(url).hostname)  # accounts.google.com
print(query["scope"])  # ['openid email profile']
print(query["state"] == [state])  # True
```

Keep the `state` in an `HttpOnly` cookie before redirecting.

## Receiving the user back

```python
import asyncio

import httpx

from tempest_common.http import HTTPClient
from tempest_common.security import constant_time_equal
from tempest_common.security.oauth import GitHubOAuthClient, OAuthTokens, OAuthUser


async def callback(
    github: GitHubOAuthClient, code: str, state: str, cookie: str
) -> OAuthUser | None:
    if not constant_time_equal(state, cookie):
        return None
    tokens: OAuthTokens = await github.exchange_code(code)
    return await github.fetch_user(tokens)


def fake_github(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/login/oauth/access_token":
        return httpx.Response(200, json={"access_token": "gho_x"})
    if request.url.path == "/user/emails":
        entry = {"email": "ana@example.com", "primary": True, "verified": True}
        return httpx.Response(200, json=[entry])
    return httpx.Response(200, json={"id": 42, "login": "ana", "email": None})


github: GitHubOAuthClient = GitHubOAuthClient(
    client_id="id",
    client_secret="secret",
    redirect_uri="https://api.example.com/auth/github/callback",
    http_client=HTTPClient(transport=httpx.MockTransport(fake_github)),
)

user: OAuthUser | None = asyncio.run(callback(github, "CODE", "st", "st"))
assert user is not None
print(user.provider, user.subject)  # github 42
print(user.email, user.email_verified)  # ana@example.com True
print(asyncio.run(callback(github, "CODE", "st", "another")))  # None
```

`fake_github` replaces the network with `httpx`'s `MockTransport`; in
production, drop `http_client` and nothing else changes.

!!! danger "Three checks that are yours"
    - Compare the callback's `state` with the cookie's. Without it, any page
      can sign the user in to somebody else's account.
    - Link to an existing account by e-mail only when
      `email_verified is True`. `None` is "the provider did not say".
    - The user's key is the pair `(provider, subject)`, never the e-mail,
      which changes owner.

## A token the client already has

A mobile app signs in by itself and hands over a ready `access_token`.
`fetch_user` says **whose** token it is, not **who it was issued to**: a
token the victim gave to another app also answers with their profile. Call
`verify_token_audience` first:

```python
import asyncio

import httpx

from tempest_common.http import HTTPClient
from tempest_common.security.oauth import (
    GoogleOAuthClient,
    OAuthTokenAudienceMismatchError,
    OAuthTokens,
)


def google_with(audience: str) -> GoogleOAuthClient:
    answer = httpx.MockTransport(lambda _: httpx.Response(200, json={"aud": audience}))
    return GoogleOAuthClient(
        client_id="web-id",
        client_secret="secret",
        redirect_uri="https://api.example.com/auth/google/callback",
        extra_audiences=["android-id"],
        http_client=HTTPClient(transport=answer),
    )


presented: OAuthTokens = OAuthTokens(access_token="ya29.x", token_type="Bearer")
print(asyncio.run(google_with("android-id").verify_token_audience(presented)))  # None

try:
    asyncio.run(google_with("another-app").verify_token_audience(presented))
except OAuthTokenAudienceMismatchError as error:
    print(error.status_code, error.code)  # 401 OAUTH_TOKEN_AUDIENCE_MISMATCH
```

`extra_audiences` lists the other client ids of the **same** application
(Android, iOS). Each value there is an app allowed to sign people in to your
service.

## Any OIDC: `OIDCProvider`

Pass the addresses from the IdP's discovery document
(`<issuer>/.well-known/openid-configuration`). To check who a token was
issued to, there are three ways:

| Option | What it does | Cost |
| --- | --- | --- |
| `token_verifier=` | checks the signature offline with `OIDCTokenVerifier` | no call per login |
| `introspection_url=` | RFC 7662 `POST`, authenticated as the client | one call |
| `tokeninfo_url=` | `GET ?access_token=` | one call, with the token in the URL and in `httpx`'s `INFO` log |

With none of the three, `verify_token_audience` refuses with
`OAuthAudienceUnverifiableError` (`501`): accepting without checking would be
worse.

## Checking the token offline: `OIDCTokenVerifier`

The realm signs the token with its private key and publishes the public one
in a JWK Set. The verifier downloads that set once, caches it and checks each
token without asking the IdP:

```python
import asyncio
import json
import time

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from tempest_common.http import HTTPClient
from tempest_common.security.oauth import OAuthTokenRejectedError, OIDCTokenVerifier

ISSUER: str = "https://id.example.com/realms/app"
realm_key: rsa.RSAPrivateKey = rsa.generate_private_key(65537, 2048)
public: dict[str, str] = json.loads(RSAAlgorithm.to_jwk(realm_key.public_key()))
jwks: dict[str, object] = {"keys": [{**public, "kid": "k1", "use": "sig"}]}

verifier: OIDCTokenVerifier = OIDCTokenVerifier(
    ISSUER,
    f"{ISSUER}/protocol/openid-connect/certs",
    http_client=HTTPClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=jwks))
    ),
)
token: str = jwt.encode(
    {"iss": ISSUER, "sub": "user-1", "azp": "api", "exp": time.time() + 300},
    realm_key,
    algorithm="RS256",
    headers={"kid": "k1"},
)


async def main() -> None:
    claims = await verifier.verify(token, accepted_audiences=["api"])
    print(claims["sub"])  # user-1
    try:
        await verifier.verify("garbage", accepted_audiences=["api"])
    except OAuthTokenRejectedError as error:
        print(error.status_code, error.details["reason"])  # 401 malformed


asyncio.run(main())
```

- The algorithm list is closed (`("RS256",)` by default) and never read from
  the token; `none` is refused even if you list it.
- `aud`, `azp` and `client_id` are checked together: Keycloak puts
  `"account"` in `aud` and the client in `azp`.
- An unknown `kid` triggers at most one fetch of the set per
  `min_refresh_interval` (60 s), so forged tokens do not turn into requests
  to the IdP.

## The errors

| Class | When | HTTP |
| --- | --- | --- |
| `OAuthTokenRejectedError` | the token is invalid, expired or revoked | `401` |
| `OAuthTokenAudienceMismatchError` | the token belongs to another app | `401` |
| `OAuthError` | the provider refused the `code` exchange or the userinfo, or answered with no token or no id | `502` |
| `OAuthProviderUnavailableError` | the IdP did not answer; retrying can work | `502` |
| `OAuthAudienceUnverifiableError` | how to check the token is not configured | `501` |

`OAuthProviderUnavailableError` subclasses `OAuthError`. All of them go
through `make_error`, so a web layer that registers its own classes gets
those (see [Errors](errors.md)).

## Recap

- `build_authorize_url` → `exchange_code` → `fetch_user`, with the `state`
  checked by you.
- `verify_token_audience` before trusting a token that arrived ready.
- `OIDCTokenVerifier` (`[oauth]` extra) checks a realm's token without asking
  the IdP.
