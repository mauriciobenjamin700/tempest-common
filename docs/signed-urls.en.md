---
description: "Signed URLs: sign_path and verify_path, an HMAC-SHA256 over path and expiry, with a purpose separating domains. Standard library only."
---

# Signed URLs

`<img src>`, `<video src>` and a download link send no `Authorization`
header. When the file is private and the frontend only talks to the
backend, the answer is the shape of a bucket's presigned URL, aimed at the
app itself: whoever already authorized the user returns
`/files/<key>?expires=<ts>&signature=<mac>`, and the route checks the
signature before serving.

## Installation

Standard library only; no extra.

## Complete example

```python
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, unquote, urlsplit

from tempest_common.errors import ForbiddenError
from tempest_common.security import (
    ExpiredSignedURLError,
    InvalidSignedURLError,
    sign_path,
    verify_path,
)

SECRET: str = "segredo-da-aplicacao"
now: datetime = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)

url: str = sign_path(
    "/api/files/relatório 2026.pdf",
    secret=SECRET,
    expires_in=timedelta(minutes=5),
    purpose="files",
    now=now,
)
print(url.split("?")[0])  # /api/files/relat%C3%B3rio%202026.pdf

parts = urlsplit(url)
query: dict[str, list[str]] = parse_qs(parts.query)
path: str = unquote(parts.path)
expires: int = int(query["expires"][0])
signature: str = query["signature"][0]
print(expires - int(now.timestamp()))  # 300

verify_path(
    path, expires=expires, signature=signature, secret=SECRET, purpose="files", now=now
)
print("ok")  # ok

try:
    verify_path(
        path,
        expires=expires,
        signature=signature,
        secret=SECRET,
        purpose="email-link",
        now=now,
    )
except InvalidSignedURLError as exc:
    print(exc.code, isinstance(exc, ForbiddenError))  # SIGNED_URL_INVALID True

try:
    verify_path(
        path,
        expires=expires,
        signature=signature,
        secret=SECRET,
        purpose="files",
        now=now + timedelta(minutes=5),
    )
except ExpiredSignedURLError as exc:
    print(exc.code, exc.status_code)  # SIGNED_URL_EXPIRED 403
```

## How the signature is built

- **Domain separation.** The MAC key is
  `HMAC-SHA256(secret, "tempest-fastapi-sdk.signed-url.v1" NUL purpose)`,
  never the raw secret. Reusing `JWT_SECRET` is safe, and a
  `purpose="files"` URL does not verify for `purpose="email-link"`.
- **What the MAC covers.** `expires` and the path. Without `expires` inside
  the MAC, the client could extend the validity at will. The rest of the
  query string is not covered.
- **Comparison** in constant time (`hmac.compare_digest`).

The label is the one `tempest-fastapi-sdk` uses: a URL one package signs,
the other verifies.

`verify_path` checks the signature **before** the expiry, so a tampered
`expires` is `InvalidSignedURLError`, never `ExpiredSignedURLError`. Both
are `ForbiddenError` (`403`): a signed URL is a capability, not a login,
and no credential would fix it.

!!! warning "Sign the decoded path"
    The signed path is the one the route receives, **decoded**.
    `sign_path` encodes it for the URL; give it the path as the route will
    see it, never an already-encoded one.

## Recap

- `sign_path(path, secret=, expires_in=, purpose=)` where the user is
  already authorized.
- `verify_path(...)` in the route; `InvalidSignedURLError` or
  `ExpiredSignedURLError` (`403`), through `make_error`.
- A different `purpose`, a different signature.
