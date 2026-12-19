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

## Recap

- `JWTUtils(secret, issuer=...)` in the `[jwt]` extra.
- `encode(payload, ttl=...)` adds `iat`/`exp` (and `iss`).
- `decode` raises `ExpiredTokenError` or `InvalidTokenError`;
  `decode_or_none` returns `None`.
