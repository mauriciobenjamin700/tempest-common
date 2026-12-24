---
description: "JWT: JWTUtils (PyJWT, [jwt] extra) signs and verifies tokens with automatic iat/exp and optional iss; refuses with InvalidTokenError or ExpiredTokenError (401)."
---

# JWT

`JWTUtils` signs and verifies JWTs with a shared secret (`HS256` by
default) or a private key (`RS256`, `ES256`). Every token carries `iat` and
`exp`; with `issuer=`, `iss` too, and `decode` refuses a token from another
issuer.

## Installation

```bash
uv add "tempest-common[jwt]"
```

Without the extra, `import tempest_common.security` works; `JWTUtils(...)`
raises `ImportError` naming `tempest-common[jwt]` and
`tempest-fastapi-sdk[auth]`.

## Complete example

```python
from datetime import timedelta
from typing import Any

from tempest_common.errors import UnauthorizedError
from tempest_common.security import ExpiredTokenError, InvalidTokenError, JWTUtils

tokens: JWTUtils = JWTUtils("chave-com-pelo-menos-32-bytes!!!!", issuer="tempest")

token: str = tokens.encode({"sub": "user-42"}, ttl=timedelta(minutes=15))
claims: dict[str, Any] = tokens.decode(token)
print(claims["sub"], claims["iss"])  # user-42 tempest
print(claims["exp"] - claims["iat"])  # 900

expired: str = tokens.encode({"sub": "user-42"}, ttl=timedelta(0))
try:
    tokens.decode(expired)
except ExpiredTokenError as exc:
    print(exc.code, exc.status_code)  # TOKEN_EXPIRED 401

other: JWTUtils = JWTUtils("outra-chave-com-32-bytes-ou-mais!", issuer="tempest")
try:
    other.decode(token)
except InvalidTokenError as exc:
    print(exc.code, isinstance(exc, UnauthorizedError))  # INVALID_TOKEN True

print(tokens.decode_or_none("lixo"))  # None
```

## The two refusals

| Class | When | `code` |
| --- | --- | --- |
| `ExpiredTokenError` | `exp` has passed | `TOKEN_EXPIRED` |
| `InvalidTokenError` | everything else: signature, issuer, missing claim, malformed token | `INVALID_TOKEN` |

Both are `UnauthorizedError` (`401`), and neither subclasses the other:
catch both to treat every refusal alike. `decode_or_none` does that and
returns `None`, for the route that downgrades the user to anonymous. The
errors go through `make_error`, so a web layer that registers its own
classes gets those (see [Errors](errors.md)).

`ttl=timedelta(0)` is a real value, not "use the default": the token has
`exp == iat` and is born expired.

!!! tip "A 32-byte secret"
    PyJWT warns (`InsecureKeyLengthWarning`) when the `HS256` HMAC key is
    shorter than 32 bytes.

## A key that arrives later: `DeferredJWTUtils`

The login router captures the instance while the application is being
assembled, before the database or the vault that holds the key can be read.
`DeferredJWTUtils` is a `JWTUtils` with no key until `bind`:

```python
import asyncio

from tempest_common.security import DeferredJWTUtils, JWTUtils

tokens: DeferredJWTUtils = DeferredJWTUtils(issuer="tempest")
captured_by_the_router: JWTUtils = tokens

print(captured_by_the_router.decode_or_none("any.thing.here"))  # None
try:
    captured_by_the_router.encode({"sub": "user-42"})
except RuntimeError as error:
    print(type(error).__name__)  # RuntimeError


async def load_signing_key() -> str:
    return "a-key-read-from-the-db-or-a-vault"


async def startup() -> None:
    tokens.bind(await load_signing_key())


asyncio.run(startup())
token: str = captured_by_the_router.encode({"sub": "user-42"})
print(captured_by_the_router.decode(token)["sub"], tokens.is_bound)  # user-42 True
```

- Before `bind` no token is issued or accepted: `encode` and `decode` raise
  `RuntimeError`, and `decode_or_none` returns `None`.
- `bind` refuses an empty key with `ValueError`. If the key cannot be read,
  let the exception stop the boot.
- A second `bind` replaces the key: tokens signed with the previous one stop
  being valid.

## What the token is for: `typ`

One secret signs the access token, the refresh token and the intermediate MFA
token. All three verify alike, so the token has to say what it is. Stamp
`typ` when you issue it and check it with `token_type_allowed` before
trusting it:

```python
from typing import Any

from tempest_common.security import (
    ACCESS_TOKEN_TYPE,
    REFRESH_TOKEN_TYPE,
    JWTUtils,
    token_type_allowed,
)

tokens: JWTUtils = JWTUtils("a-key-with-at-least-32-bytes!!!!!")
refresh: str = tokens.encode({"sub": "user-42", "typ": REFRESH_TOKEN_TYPE})
claims: dict[str, Any] = tokens.decode(refresh)

print(token_type_allowed(claims, [ACCESS_TOKEN_TYPE]))  # False
print(token_type_allowed(claims, [REFRESH_TOKEN_TYPE]))  # True
print(token_type_allowed({"sub": "user-42"}, [ACCESS_TOKEN_TYPE]))  # True
print(token_type_allowed({"sub": "user-42"}, [ACCESS_TOKEN_TYPE], strict=True))  # False
```

!!! warning "Without `typ`, the default accepts"
    A token issued before `typ` existed passes, so an upgrade does not drop
    every open session. In a new service, or once the migration window is
    over, pass `strict=True`.

Without `typ`, the type is also read from the `type` and `token_type` claims
(`legacy_claims=` replaces the list) and from `purpose`: a
`{"purpose": "password_reset"}` token passes only where `"password_reset"`
is listed.

## How and by whom: `amr` and `act`

```python
from tempest_common.security import MFA_AMR, token_actor, token_amr

session: dict[str, object] = {"sub": "user-42", "amr": list(MFA_AMR)}
print(token_amr(session))  # ('pwd', 'otp')
print(token_amr({"sub": "user-42"}))  # None

impersonated: dict[str, object] = {"sub": "user-42", "act": {"sub": "operator-7"}}
print(token_actor(impersonated))  # operator-7
print(token_actor(session))  # None
```

- `token_amr` returns how the session was authenticated (RFC 8176). `None`
  is "no second factor proven".
- `token_actor` returns who acts behind the token (RFC 8693). A malformed
  `act` becomes `"unknown"`, never `None`: a broken delegation does not pass
  for the user's own session.

## Closing the connection at `exp`

A WebSocket authenticates only in the handshake. `token_deadline` reads the
`exp` of the token you **already accepted** and returns the instant on the
event loop's clock:

```python
import asyncio
from datetime import timedelta

from tempest_common.security import JWTUtils, token_deadline


async def serve(token: str) -> str:
    try:
        async with asyncio.timeout_at(token_deadline(token)):
            await asyncio.sleep(3600)
    except TimeoutError:
        return "close with 4401"
    return "the client left"


tokens: JWTUtils = JWTUtils("a-key-with-at-least-32-bytes!!!!!")
print(asyncio.run(serve(tokens.encode({"sub": "u"}, ttl=timedelta(seconds=0)))))  # close with 4401
```

!!! danger "This is not verification"
    `token_deadline` and `unverified_jwt_expiry` read `exp` **without
    checking the signature**. Call them only after `decode` accepted the
    token. An opaque token and a guest (`None`) return `None`: no deadline.

## Recap

- `JWTUtils(secret, issuer=...)` in the `[jwt]` extra; `DeferredJWTUtils` when
  the key only arrives at boot.
- `encode(payload, ttl=...)` adds `iat`/`exp` (and `iss`).
- `decode` raises `ExpiredTokenError` or `InvalidTokenError`;
  `decode_or_none` returns `None`.
- `token_type_allowed` says what the token is for; `token_amr` and
  `token_actor`, how and by whom.
- `token_deadline` closes the connection at the accepted token's `exp`.
