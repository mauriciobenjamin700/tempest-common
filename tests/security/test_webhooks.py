"""Tests for the HMAC and RSA webhook signature verifiers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import sys

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from tempest_common.security import (
    RSAWebhookSignatureVerifier,
    WebhookSignatureVerifier,
)

BODY: bytes = b'{"event":"ping"}'


class TestHmacVerifier:
    """HMAC computation, comparison and construction refusals."""

    def test_verify_passes_with_hex_signature(self) -> None:
        verifier = WebhookSignatureVerifier("topsecret")
        signature = hmac.new(b"topsecret", BODY, hashlib.sha256).hexdigest()
        assert verifier.verify(BODY, signature) is True

    def test_verify_rejects_tampered_body(self) -> None:
        verifier = WebhookSignatureVerifier("topsecret")
        signature = hmac.new(b"topsecret", BODY, hashlib.sha256).hexdigest()
        assert verifier.verify(b'{"event":"tampered"}', signature) is False

    def test_verify_rejects_another_secret(self) -> None:
        signature = WebhookSignatureVerifier("topsecret").expected(BODY)
        assert WebhookSignatureVerifier("other").verify(BODY, signature) is False

    def test_base64_encoding_round_trip(self) -> None:
        verifier = WebhookSignatureVerifier("topsecret", encoding="base64")
        body = b"hello"
        signature = base64.b64encode(
            hmac.new(b"topsecret", body, hashlib.sha256).digest(),
        ).decode()
        assert verifier.verify(body, signature) is True

    def test_prefix_is_stripped_before_compare(self) -> None:
        verifier = WebhookSignatureVerifier("topsecret", prefix="sha256=")
        body = b"hi"
        signature = "sha256=" + hmac.new(b"topsecret", body, hashlib.sha256).hexdigest()
        assert verifier.verify(body, signature) is True

    def test_matches_the_vector_github_publishes(self) -> None:
        """The example of GitHub's "Validating webhook deliveries" page."""
        verifier = WebhookSignatureVerifier(
            "It's a Secret to Everybody",
            header_name="X-Hub-Signature-256",
            prefix="sha256=",
        )
        published = (
            "sha256=757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17"
        )
        assert verifier.verify(b"Hello, World!", published) is True

    def test_a_signed_timestamp_is_verified_with_the_body(self) -> None:
        """Stripe signs ``f"{timestamp}.{body}"``: a rewritten timestamp fails."""
        verifier = WebhookSignatureVerifier("whsec")
        signature = verifier.expected(b"1700000000." + BODY)
        assert verifier.verify(b"1700000000." + BODY, signature) is True
        assert verifier.verify(b"1700009999." + BODY, signature) is False

    @pytest.mark.parametrize(
        "signature",
        ["", "deadbeef", "\xe9" * 64, "\ud800", "0" * 64, "sha256="],
        ids=["empty", "short", "latin-1", "lone-surrogate", "zeros", "prefix-only"],
    )
    def test_a_forged_header_is_refused_not_raised(self, signature: str) -> None:
        """Whatever the client sends as signature answers ``False``."""
        verifier = WebhookSignatureVerifier("topsecret", prefix="sha256=")
        assert verifier.verify(BODY, signature) is False

    def test_a_truncated_signature_is_refused(self) -> None:
        """A correct prefix of the digest is not the digest."""
        verifier = WebhookSignatureVerifier("topsecret")
        assert verifier.verify(BODY, verifier.expected(BODY)[:-1]) is False

    def test_invalid_encoding_raises(self) -> None:
        with pytest.raises(ValueError, match="encoding"):
            WebhookSignatureVerifier("s", encoding="invalid")

    def test_invalid_algorithm_raises(self) -> None:
        with pytest.raises(ValueError, match="unsupported"):
            WebhookSignatureVerifier("s", algorithm="md7")

    @pytest.mark.parametrize("secret", ["", "  ", b"", b" "])
    def test_empty_secret_raises(self, secret: str | bytes) -> None:
        """An empty key makes every HMAC computable, so it is refused."""
        with pytest.raises(ValueError, match="must not be empty"):
            WebhookSignatureVerifier(secret)

    def test_the_repr_does_not_carry_the_secret(self) -> None:
        assert "topsecret" not in repr(WebhookSignatureVerifier("topsecret"))


@pytest.fixture(scope="module")
def private_key() -> rsa.RSAPrivateKey:
    """One RSA key per module: generating 2048 bits is the slow part."""
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _public_pem(key: rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey) -> str:
    """Serialize the public half as the PEM a provider publishes.

    Args:
        key (rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey): The private key.

    Returns:
        str: The ``SubjectPublicKeyInfo`` PEM.
    """
    return (
        key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )


def _sign(
    private: rsa.RSAPrivateKey,
    body: bytes,
    algorithm: hashes.HashAlgorithm | None = None,
) -> str:
    """Sign ``body`` the way the provider does.

    Args:
        private (rsa.RSAPrivateKey): The provider's key.
        body (bytes): The delivery.
        algorithm (hashes.HashAlgorithm | None): The digest; ``None`` is
            SHA-256.

    Returns:
        str: The base64 header value.
    """
    signature = private.sign(body, padding.PKCS1v15(), algorithm or hashes.SHA256())
    return base64.b64encode(signature).decode("ascii")


class TestRsaVerifier:
    """RSA verification: every failure is ``False``, never an exception."""

    def test_valid_signature_verifies(self, private_key: rsa.RSAPrivateKey) -> None:
        verifier = RSAWebhookSignatureVerifier(_public_pem(private_key))
        body = b'{"event":"OPENPIX:CHARGE_COMPLETED"}'
        assert verifier.verify(body, _sign(private_key, body)) is True

    def test_a_bytes_key_verifies(self, private_key: rsa.RSAPrivateKey) -> None:
        verifier = RSAWebhookSignatureVerifier(_public_pem(private_key).encode())
        assert verifier.verify(BODY, _sign(private_key, BODY)) is True

    def test_tampered_body_fails(self, private_key: rsa.RSAPrivateKey) -> None:
        verifier = RSAWebhookSignatureVerifier(_public_pem(private_key))
        assert verifier.verify(b"tampered", _sign(private_key, b"original")) is False

    def test_wrong_key_fails(self, private_key: rsa.RSAPrivateKey) -> None:
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        verifier = RSAWebhookSignatureVerifier(_public_pem(other))
        assert verifier.verify(BODY, _sign(private_key, BODY)) is False

    def test_another_digest_fails(self, private_key: rsa.RSAPrivateKey) -> None:
        """A SHA-512 signature does not pass a SHA-256 verifier."""
        signature = _sign(private_key, BODY, hashes.SHA512())
        pem = _public_pem(private_key)
        assert RSAWebhookSignatureVerifier(pem).verify(BODY, signature) is False
        assert (
            RSAWebhookSignatureVerifier(pem, algorithm="sha512").verify(BODY, signature)
            is True
        )

    @pytest.mark.parametrize(
        "signature",
        ["", "!!!not-base64!!!", "AAAA", "\xe9"],
        ids=["empty", "not-base64", "short", "latin-1"],
    )
    def test_a_forged_header_is_refused_not_raised(
        self, private_key: rsa.RSAPrivateKey, signature: str
    ) -> None:
        verifier = RSAWebhookSignatureVerifier(_public_pem(private_key))
        assert verifier.verify(BODY, signature) is False

    def test_an_unparseable_key_refuses_everything(
        self, private_key: rsa.RSAPrivateKey
    ) -> None:
        verifier = RSAWebhookSignatureVerifier("not a pem")
        assert verifier.verify(BODY, _sign(private_key, BODY)) is False

    def test_a_key_that_is_not_rsa_refuses_everything(
        self, private_key: rsa.RSAPrivateKey
    ) -> None:
        curve_key = ec.generate_private_key(ec.SECP256R1())
        verifier = RSAWebhookSignatureVerifier(_public_pem(curve_key))
        assert verifier.verify(BODY, _sign(private_key, BODY)) is False

    def test_rejects_bad_algorithm(self, private_key: rsa.RSAPrivateKey) -> None:
        with pytest.raises(ValueError, match="sha256/sha384/sha512"):
            RSAWebhookSignatureVerifier(_public_pem(private_key), algorithm="md5")

    def test_without_cryptography_the_error_names_the_extra(
        self, private_key: rsa.RSAPrivateKey, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        verifier = RSAWebhookSignatureVerifier(_public_pem(private_key))
        monkeypatch.setitem(sys.modules, "cryptography.exceptions", None)
        with pytest.raises(ImportError, match=r"tempest-common\[storage-encryption\]"):
            verifier.verify(BODY, "AAAA")
