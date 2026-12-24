---
description: "IdTokenSigner: a compact, deterministic, stateless token over a UUID, for check-in QR codes and confirmation links. HMAC-SHA256, standard library only."
---

# Signed ids

A check-in QR code carries the registration id. If it is the id alone,
whoever guesses another one gets in as somebody else. `IdTokenSigner` adds
the proof that your service wrote that id, with no table and no expiry.

## Installation

Standard library only; no extra.

## Complete example

```python
from uuid import UUID

from tempest_common.security import IdTokenSigner

signer: IdTokenSigner = IdTokenSigner("application-secret", "check-in")
registration: UUID = UUID("6f1c2d3e-4b5a-6978-8796-a5b4c3d2e1f0")

token: str = signer.sign(registration)
print(token)  # v1.6f1c2d3e4b5a69788796a5b4c3d2e1f0.BjoqT0jabX_7Lhlb48-BB9O41OOIYhoHjZbps_IBgAQ
print(signer.verify(token) == registration)  # True

other: str = token.replace("6f1c", "0000")
print(signer.verify(other))  # None
print(signer.verify("garbage"))  # None

download: IdTokenSigner = IdTokenSigner("application-secret", "download")
print(download.verify(token))  # None
```

- The format is `v<version>.<id in hexadecimal>.<signature>`: 79 characters
  that need no escaping in a URL.
- The same id always gives the same token: you can draw the QR code again
  instead of storing the image.
- `verify` returns `None` for anything the signer itself did not write, with
  no exception: an altered or truncated signature, another context, another
  version, an uppercase or hyphenated id.

## One context per use

The second argument keeps the uses apart: a `"check-in"` token is worth
nothing in `"download"`. The key is derived from the secret with the context,
so reusing `JWT_SECRET` is safe.

## Replacing the secret

Sign with a new `version` and keep reading the old one while its tokens are
in circulation:

```python
from uuid import UUID, uuid4

from tempest_common.security import IdTokenSigner

previous: IdTokenSigner = IdTokenSigner("old-secret", "check-in")
current: IdTokenSigner = IdTokenSigner("new-secret", "check-in", version=2)


def read(token: str) -> UUID | None:
    return current.verify(token) or previous.verify(token)


record: UUID = uuid4()
print(read(previous.sign(record)) == record)  # True
print(read(current.sign(record)) == record)  # True
```

!!! warning "What it does not do"
    The id is readable by whoever has the token: this is a signature, not
    encryption. The token does not expire and is not revoked by itself. After
    `verify`, look the record up and check its state (registration cancelled,
    check-in already done). For a link with an expiry, use
    [signed URLs](signed-urls.md); for single use, an
    [opaque token](security.md#opaque-tokens).

## Recap

- `IdTokenSigner(secret, context)` with `sign(id)` and `verify(token)`.
- Stateless and deterministic: good for printed paper.
- `version` replaces the secret without invalidating everything at once.
