"""Verify the signature of an inbound webhook, without a web framework.

A webhook endpoint is public, so the signature over the **raw** body is the
only thing that tells a provider's delivery from anybody's ``POST``. Two
schemes cover the providers in use:

* :class:`WebhookSignatureVerifier` -- symmetric HMAC over a shared secret
  (GitHub, Stripe).
* :class:`RSAWebhookSignatureVerifier` -- RSA ``PKCS1v15`` over a public key
  the provider publishes (OpenPix/Woovi). It needs ``cryptography``, imported
  on the first :meth:`~RSAWebhookSignatureVerifier.verify`.

Both answer a ``bool`` and never read a request: the web layer passes the
body bytes and the header value, and decides what refusing looks like. Pass
the bytes exactly as received; re-serializing the JSON changes them and
breaks the signature.

Copied from ``tempest_fastapi_sdk.api.webhooks`` (1.9.0) with the same public
names, minus the ``.dependency()`` methods, which are FastAPI and stay there.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Final

from tempest_common.security.constant_time import constant_time_equal

_MISSING_CRYPTOGRAPHY_MESSAGE: Final[str] = (
    "RSAWebhookSignatureVerifier requires cryptography: install "
    "tempest-common[storage-encryption] (tempest-fastapi-sdk[webpush] "
    "brings it too)."
)
"""``ImportError`` message raised when ``cryptography`` is not installed.

It names both extras that carry it: ``tempest-common[storage-encryption]``
and ``tempest-fastapi-sdk[webpush]``, whose class extends this one.
"""


class WebhookSignatureVerifier:
    """Validate HMAC-signed webhook payloads (Stripe/GitHub-style).

    Providers usually compute ``hmac(secret, body)`` with a fixed algorithm
    and ship the digest in a request header (hex or base64). This helper
    centralizes the verification using
    :func:`~tempest_common.security.constant_time_equal`, so a header with
    any character is refused instead of raising.

    Only the body is signed, so a captured delivery stays valid until the
    secret rotates. When the provider signs a timestamp together with the
    body (Stripe signs ``f"{timestamp}.{body}"``), verify that string and
    check the timestamp's age.

    Attributes:
        secret (bytes): The shared secret as bytes.
        algorithm (str): The hashlib algorithm name.
        header_name (str): The request header carrying the signature.
        encoding (str): How the signature is encoded — ``"hex"`` or
            ``"base64"``.
        prefix (str): Optional fixed prefix (e.g. ``"sha256="``).
    """

    def __init__(
        self,
        secret: str | bytes,
        *,
        algorithm: str = "sha256",
        header_name: str = "X-Signature",
        encoding: str = "hex",
        prefix: str = "",
    ) -> None:
        """Initialize the verifier.

        Args:
            secret (str | bytes): The shared secret. Strings are
                encoded as UTF-8.
            algorithm (str): hashlib algorithm name (``"sha256"``,
                ``"sha512"``, ...).
            header_name (str): Header carrying the signature. Not read
                here: it is where the web layer looks.
            encoding (str): ``"hex"`` (default) or ``"base64"``.
            prefix (str): Optional fixed prefix on the header value
                (e.g. ``"sha256="``). Stripped before comparison.

        Raises:
            ValueError: When ``encoding`` or ``algorithm`` is unknown, or
                when ``secret`` is empty or only whitespace. An HMAC under
                an empty key is a digest anyone can compute, so a verifier
                built from an unset setting would accept every forged
                delivery; refusing at construction surfaces the missing
                configuration at boot instead.
        """
        if encoding not in {"hex", "base64"}:
            raise ValueError("encoding must be 'hex' or 'base64'")
        if algorithm not in hashlib.algorithms_guaranteed:
            raise ValueError(f"unsupported hashlib algorithm: {algorithm}")
        self.secret: bytes = secret.encode() if isinstance(secret, str) else secret
        if not self.secret.strip():
            raise ValueError("webhook signing secret must not be empty")
        self.algorithm: str = algorithm
        self.header_name: str = header_name
        self.encoding: str = encoding
        self.prefix: str = prefix

    def expected(self, body: bytes) -> str:
        """Return the expected signature for ``body``.

        Args:
            body (bytes): The raw request body to sign.

        Returns:
            str: The signature encoded per :attr:`encoding`, without
            :attr:`prefix`.
        """
        mac = hmac.new(self.secret, body, getattr(hashlib, self.algorithm))
        if self.encoding == "hex":
            return mac.hexdigest()
        return base64.b64encode(mac.digest()).decode("ascii")

    def verify(self, body: bytes, signature: str) -> bool:
        """Check ``signature`` against ``body`` in constant time.

        Args:
            body (bytes): The raw request body.
            signature (str): The provider-supplied signature
                (including any configured :attr:`prefix`).

        Returns:
            bool: ``True`` when the signature matches.
        """
        if self.prefix and signature.startswith(self.prefix):
            signature = signature[len(self.prefix) :]
        return constant_time_equal(self.expected(body), signature)


class RSAWebhookSignatureVerifier:
    """Validate RSA-signed webhook payloads (OpenPix/Woovi-style).

    Some providers sign each webhook with their PRIVATE key and publish
    a well-known PUBLIC key; the receiver verifies the asymmetric
    signature over the raw body. This complements
    :class:`WebhookSignatureVerifier` (symmetric HMAC) for those
    gateways. Uses ``RSASSA-PKCS1-v1_5`` over a configurable hash.

    Requires ``cryptography`` (the ``[storage-encryption]`` extra); the
    import is deferred to the first :meth:`verify`.

    Attributes:
        public_key_pem (bytes): The PEM-encoded provider public key.
        algorithm (str): Hash algorithm name (``"sha256"`` default).
        header_name (str): Header carrying the base64 signature.
    """

    def __init__(
        self,
        public_key_pem: str | bytes,
        *,
        algorithm: str = "sha256",
        header_name: str = "x-webhook-signature",
    ) -> None:
        """Initialize the verifier.

        Args:
            public_key_pem (str | bytes): PEM-encoded RSA public key.
                Strings are encoded as UTF-8.
            algorithm (str): Hash algorithm — ``"sha256"`` (default),
                ``"sha384"`` or ``"sha512"``.
            header_name (str): Header carrying the base64 signature. Not
                read here: it is where the web layer looks.

        Raises:
            ValueError: If ``algorithm`` is not a supported SHA-2 hash.
        """
        if algorithm not in {"sha256", "sha384", "sha512"}:
            raise ValueError(
                "algorithm must be one of sha256/sha384/sha512",
            )
        self.public_key_pem: bytes = (
            public_key_pem.encode("utf-8")
            if isinstance(public_key_pem, str)
            else public_key_pem
        )
        self.algorithm: str = algorithm
        self.header_name: str = header_name

    def verify(self, body: bytes, signature: str) -> bool:
        """Verify a base64 RSA signature over ``body`` in one shot.

        Args:
            body (bytes): The raw request body, exactly as received
                (never re-serialized — re-encoding changes the bytes
                and breaks the signature).
            signature (str): The base64-encoded signature header value.

        Returns:
            bool: ``True`` when the signature verifies against the
                configured public key, ``False`` on any failure
                (bad signature, malformed base64, unparseable key).

        Raises:
            ImportError: If ``cryptography`` is not installed.
        """
        try:
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import padding
            from cryptography.hazmat.primitives.asymmetric.rsa import (
                RSAPublicKey,
            )
        except ImportError as exc:
            raise ImportError(_MISSING_CRYPTOGRAPHY_MESSAGE) from exc

        if not signature:
            return False

        hash_algorithm: hashes.HashAlgorithm = {
            "sha256": hashes.SHA256(),
            "sha384": hashes.SHA384(),
            "sha512": hashes.SHA512(),
        }[self.algorithm]

        try:
            public_key = serialization.load_pem_public_key(
                self.public_key_pem,
            )
            if not isinstance(public_key, RSAPublicKey):
                return False
            public_key.verify(
                base64.b64decode(signature),
                body,
                padding.PKCS1v15(),
                hash_algorithm,
            )
        except (InvalidSignature, ValueError, TypeError):
            return False
        return True


__all__: list[str] = [
    "RSAWebhookSignatureVerifier",
    "WebhookSignatureVerifier",
]
