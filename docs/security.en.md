---
description: "Secrets: constant-time comparison, opaque tokens stored only as a hash, and TOTP with a provisioning QR code ([totp] extra)."
---

# Security

Three pieces for secrets that travel to the user and back:

- `constant_time_equal` compares what the client sent with the expected
  secret in constant time.
- Opaque tokens (`generate_opaque_token` and friends) are for password-reset
  links, e-mail verification, invitations: the text goes to the user once,
  and the database keeps only its SHA-256.
- `TOTPHelper` issues and checks the 6-digit codes of an authenticator app
  (RFC 6238), and `provisioning_qr_terminal`/`provisioning_qr_data_uri` draw
  the QR code the app scans.

The same subpackage carries [passwords](passwords.md), [JWT](jwt.md),
[signed URLs](signed-urls.md), [signed ids](signed-ids.md), the
[webhook signature](webhooks.md) and the [attempt throttle](throttle.md),
each with its own page.

## Installation

The comparison and the tokens are standard library only. TOTP needs the
`[totp]` extra (`pyotp` and `segno`):

```bash
uv add "tempest-common[totp]"
```

Without the extra, `import tempest_common.security` works; the
`ImportError`, naming the extra, appears only at the first call that needs
it.

## Complete example

```python
import pyotp

from tempest_common.security import (
    TOTPHelper,
    constant_time_equal,
    generate_opaque_token,
    provisioning_qr_data_uri,
    verify_opaque_token,
)

print(constant_time_equal("café", "café"))  # True
print(constant_time_equal("é", "b"))  # False

plaintext, token_hash = generate_opaque_token()
print(len(token_hash))  # 64
print(verify_opaque_token(plaintext, token_hash))  # True
print(verify_opaque_token("another-token", token_hash))  # False

totp: TOTPHelper = TOTPHelper(issuer="Tempest")
secret: str = totp.generate_secret()
print(len(secret))  # 32
uri: str = totp.provisioning_uri("JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP", "ana@example.com")
print(uri)  # otpauth://totp/Tempest:ana%40example.com?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP&issuer=Tempest
print(totp.verify(secret, pyotp.TOTP(secret).now()))  # True
print(totp.verify(secret, "12345a"))  # False
print(provisioning_qr_data_uri(uri)[:26])  # data:image/svg+xml;base64,
```

## Constant-time comparison

`hmac.compare_digest` accepts two `str` only when both are ASCII; with any
other character it raises `TypeError`. A header decoded as latin-1 carrying
one byte above `0x7f` turned a refusal into a `500`. `constant_time_equal`
compares the UTF-8 bytes and gives the answer `==` would, for any input.

## Opaque tokens

1. `generate_opaque_token()` returns `(text, hash)`.
2. Store the `hash` (and an expiry); send the `text` to the user.
3. On the way back, `verify_opaque_token(received_text, stored_hash)`.

A database leak hands out no usable token: only the digests.

## TOTP

- `generate_secret()` returns 32 base32 characters, 160 bits.
- `verify(secret, code, window=1)` accepts the previous, current and next
  step (90 s) to absorb clock drift. A code that is not exactly six ASCII
  digits is refused.
- `matching_step` returns **which** 30 s step produced the code. Store the
  last accepted step and refuse a code from that step or an earlier one:
  that is what makes a code single-use.

!!! warning "The QR code is the secret"
    Whoever photographs the QR code can generate every future code. Show it
    once, never log it and never store the image.

## VAPID subject

Web Push signs a JWT whose `sub` must be `mailto:<email>` or
`https://<host>`. `py_vapid` refuses anything else only on the first send,
with the message of a missing claim. `check_vapid_subject` applies the same
rule where the configuration is read:

```python
from tempest_common.security import check_vapid_subject, is_valid_vapid_subject

print(is_valid_vapid_subject("mailto:ops@example.com"))  # True

try:
    check_vapid_subject("ops@example.com")
except ValueError as error:
    print(error)  # VAPID_SUBJECT must be 'mailto:<email>' or 'https://<host>' (got a bare e-mail; prefix it with 'mailto:')
```

Standard library only; the pattern is the one of `py_vapid` 1.9.4, checked by
a test.

## Recap

- `constant_time_equal` for every secret that comes from the client.
- Opaque token: the user gets the text, the database keeps the hash.
- TOTP in the `[totp]` extra; `matching_step` for single use.
