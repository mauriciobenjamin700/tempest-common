"""Tests for :class:`tempest_common.security.IdTokenSigner`."""

from __future__ import annotations

import base64
import hashlib
import hmac
from uuid import UUID, uuid4

import pytest

from tempest_common.security import IdTokenSigner

SECRET: str = "an-application-secret-of-32-bytes!"
RECORD: UUID = UUID("6f1c2d3e-4b5a-6978-8796-a5b4c3d2e1f0")


def _signer(
    secret: str | bytes = SECRET, context: str = "check-in", version: int = 1
) -> IdTokenSigner:
    """Build a signer, one argument away from the default one.

    Args:
        secret (str | bytes): The application secret.
        context (str): The use.
        version (int): The token version.

    Returns:
        IdTokenSigner: The signer.
    """
    return IdTokenSigner(secret, context, version)


class TestSign:
    """The token's shape is a contract: it is printed on paper."""

    def test_round_trip(self) -> None:
        signer = _signer()
        for record in (RECORD, uuid4(), UUID(int=0), UUID(int=2**128 - 1)):
            assert signer.verify(signer.sign(record)) == record

    def test_the_token_is_the_documented_construction(self) -> None:
        """Computed here from ``hmac`` alone, so a change of format fails."""
        key = hmac.new(
            SECRET.encode(), b"tempest-common.id-token.v1\x00check-in", hashlib.sha256
        ).digest()
        payload = f"v1.{RECORD.hex}"
        digest = hmac.new(key, payload.encode(), hashlib.sha256).digest()
        signature = base64.urlsafe_b64encode(digest).decode().rstrip("=")
        assert _signer().sign(RECORD) == f"{payload}.{signature}"
        assert len(_signer().sign(RECORD)) == 79

    def test_the_same_id_always_gives_the_same_token(self) -> None:
        assert _signer().sign(RECORD) == _signer(SECRET.encode()).sign(RECORD)


class TestVerifyRefuses:
    """Every refusal is ``None``, never an exception."""

    def test_another_context(self) -> None:
        assert _signer(context="download").verify(_signer().sign(RECORD)) is None

    def test_another_secret(self) -> None:
        assert _signer(SECRET + "x").verify(_signer().sign(RECORD)) is None

    def test_another_version(self) -> None:
        assert _signer(version=2).verify(_signer(version=1).sign(RECORD)) is None

    def test_a_rewritten_version(self) -> None:
        """The version is inside the MAC, not only a prefix."""
        token = _signer(version=1).sign(RECORD)
        assert _signer(version=2).verify("v2" + token.removeprefix("v1")) is None

    def test_a_context_cannot_be_split_differently(self) -> None:
        assert _signer(context="a\x00b").sign(RECORD) != _signer(context="a").sign(
            RECORD
        )

    def test_a_swapped_id(self) -> None:
        signature = _signer().sign(RECORD).rpartition(".")[2]
        assert _signer().verify(f"v1.{uuid4().hex}.{signature}") is None

    def test_every_altered_or_truncated_character(self) -> None:
        signer = _signer()
        token = signer.sign(RECORD)
        for index, char in enumerate(token):
            swapped = "A" if char != "A" else "B"
            altered = token[:index] + swapped + token[index + 1 :]
            assert signer.verify(altered) is None
            assert signer.verify(token[:index]) is None

    def test_the_unused_bits_of_the_last_character(self) -> None:
        """43 base64 characters hold 258 bits: two spellings decode alike."""
        signer = _signer()
        token = signer.sign(RECORD)
        signature = token.rpartition(".")[2]
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        twin = alphabet[alphabet.index(signature[-1]) ^ 1]
        alias = token[:-1] + twin
        assert base64.urlsafe_b64decode(
            alias.rpartition(".")[2] + "="
        ) == base64.urlsafe_b64decode(signature + "=")
        assert signer.verify(alias) is None

    @pytest.mark.parametrize(
        "rewrite",
        [str.upper, "{}=".format, "{}\n".format, " {}".format],
        ids=["uppercase", "padding", "newline", "leading-space"],
    )
    def test_another_spelling_of_a_valid_token(self, rewrite: object) -> None:
        assert callable(rewrite)
        assert _signer().verify(rewrite(_signer().sign(RECORD))) is None

    @pytest.mark.parametrize(
        "token",
        [
            "",
            "lixo",
            "v1..",
            f"v1.{RECORD}.{'A' * 43}",
            f"v0.{RECORD.hex}.{'A' * 43}",
            f"v1.{RECORD.hex}.{'é' * 43}",
            f"v1.{RECORD.hex}.\ud800",
            f"v{'9' * 5000}.{RECORD.hex}.{'A' * 43}",
        ],
        ids=[
            "empty",
            "garbage",
            "empty-parts",
            "hyphenated-id",
            "version-zero",
            "non-ascii",
            "lone-surrogate",
            "huge-version",
        ],
    )
    def test_malformed_input(self, token: str) -> None:
        assert _signer().verify(token) is None


class TestConstruction:
    """A signer that could sign for anybody is never built."""

    @pytest.mark.parametrize("secret", ["", "  ", b"", b" "])
    def test_an_empty_secret(self, secret: str | bytes) -> None:
        with pytest.raises(ValueError, match="secret must not be empty"):
            _signer(secret)

    @pytest.mark.parametrize("context", ["", "  "])
    def test_an_empty_context(self, context: str) -> None:
        with pytest.raises(ValueError, match="context must not be empty"):
            _signer(context=context)

    @pytest.mark.parametrize("version", [0, -1])
    def test_a_version_below_one(self, version: int) -> None:
        with pytest.raises(ValueError, match="at least 1"):
            _signer(version=version)

    def test_neither_the_secret_nor_the_key_is_readable(self) -> None:
        signer = _signer()
        assert repr(signer) == "IdTokenSigner(context='check-in', version=1)"
        assert SECRET not in str(vars(signer))
