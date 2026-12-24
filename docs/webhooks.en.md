---
description: "Webhooks: WebhookSignatureVerifier (HMAC) and RSAWebhookSignatureVerifier (RSA, [storage-encryption] extra) check the raw body's signature, without a framework."
---

# Webhooks

The route that receives a webhook is public: anybody can `POST` to it. What
tells the provider's delivery from a forged one is the **signature of the raw
body** sent in a header. There are two schemes:

| Class | Scheme | Who uses it |
| --- | --- | --- |
| `WebhookSignatureVerifier` | HMAC over a shared secret | GitHub, Stripe |
| `RSAWebhookSignatureVerifier` | RSA `PKCS1v15` with the provider's public key | OpenPix/Woovi |

Both return a `bool` and read no request: your web layer passes the body
bytes and the header value.

## Installation

HMAC is standard library only. RSA uses `cryptography`, from the
`[storage-encryption]` extra:

```bash
uv add "tempest-common[storage-encryption]"
```

Without the extra, `import tempest_common.security` works; the RSA `verify`
raises `ImportError` naming the extra.

## HMAC

The values are the ones in the example GitHub publishes on the "Validating
webhook deliveries" page:

```python
from tempest_common.security import WebhookSignatureVerifier

verifier: WebhookSignatureVerifier = WebhookSignatureVerifier(
    "It's a Secret to Everybody",
    header_name="X-Hub-Signature-256",
    prefix="sha256=",
)

body: bytes = b"Hello, World!"
header: str = "sha256=757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17"

print(verifier.verify(body, header))  # True
print(verifier.verify(b"Hello, World?", header))  # False
print(verifier.verify(body, "é"))  # False
```

- `header_name` is not read here: it is where your web layer looks.
- `prefix` is dropped from the value before the comparison, which runs in
  constant time.
- For a provider that sends base64, `encoding="base64"`.
- `expected(body)` returns the signature, for whoever signs their own sends.

!!! warning "Pass the bytes that arrived"
    Decoding the JSON and serializing it again changes whitespace and key
    order, and the signature stops matching. Read the raw body, verify, and
    only then decode.

An empty secret is refused at construction: anybody can compute an HMAC under
an empty key.

```python
from tempest_common.security import WebhookSignatureVerifier

try:
    WebhookSignatureVerifier("")
except ValueError as error:
    print(error)  # webhook signing secret must not be empty
```

## Replay

The signature covers the body alone, so a captured delivery stays valid. A
provider that signs the instant together with the body closes that; Stripe
signs `<timestamp>.<body>`:

```python
import time

from tempest_common.security import WebhookSignatureVerifier

verifier: WebhookSignatureVerifier = WebhookSignatureVerifier("whsec_example")
body: bytes = b'{"type":"invoice.paid"}'
sent_at: int = int(time.time())
signature: str = verifier.expected(f"{sent_at}.".encode() + body)


def accepts(timestamp: int, body: bytes, signature: str) -> bool:
    signed: bytes = f"{timestamp}.".encode() + body
    return verifier.verify(signed, signature) and abs(time.time() - timestamp) <= 300


print(accepts(sent_at, body, signature))  # True
print(accepts(sent_at + 60, body, signature))  # False
```

Changing the timestamp breaks the signature, and an old timestamp is refused
by its age.

## RSA

The provider signs with its private key and publishes the public one. The
example generates a pair only to run by itself:

```python
import base64

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from tempest_common.security import RSAWebhookSignatureVerifier

private: rsa.RSAPrivateKey = rsa.generate_private_key(public_exponent=65537, key_size=2048)
public_pem: bytes = private.public_key().public_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PublicFormat.SubjectPublicKeyInfo,
)
body: bytes = b'{"event":"OPENPIX:CHARGE_COMPLETED"}'
header: str = base64.b64encode(
    private.sign(body, padding.PKCS1v15(), hashes.SHA256())
).decode()

verifier: RSAWebhookSignatureVerifier = RSAWebhookSignatureVerifier(public_pem)
print(verifier.verify(body, header))  # True
print(verifier.verify(b"{}", header))  # False
print(verifier.verify(body, "this is not base64"))  # False
```

`algorithm=` takes `"sha256"` (default), `"sha384"` and `"sha512"`. A key
that is not a PEM, or not RSA, refuses every delivery.

## In FastAPI

The classes of the same name in `tempest-fastapi-sdk` add `.dependency()`,
which reads the body and the header from the request and answers `401`.

## Recap

- `WebhookSignatureVerifier` for HMAC, `RSAWebhookSignatureVerifier` for RSA.
- Always over the raw bytes, before decoding.
- Replay is closed by the timestamp **inside** what is signed.
