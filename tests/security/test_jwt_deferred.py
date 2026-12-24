"""Tests for :class:`tempest_common.security.DeferredJWTUtils`."""

from __future__ import annotations

import sys
from datetime import timedelta

import pytest

from tempest_common.security import (
    DeferredJWTUtils,
    ExpiredTokenError,
    InvalidTokenError,
    JWTUtils,
)

KEY: str = "k" * 32
OTHER_KEY: str = "o" * 32


class TestBeforeTheBind:
    """No token is issued or accepted without a key."""

    def test_encode_and_decode_raise(self) -> None:
        tokens = DeferredJWTUtils()
        valid_elsewhere = JWTUtils(KEY).encode({"sub": "u1"})
        assert tokens.is_bound is False
        with pytest.raises(RuntimeError, match=r"call bind\(secret\)"):
            tokens.encode({"sub": "u1"})
        with pytest.raises(RuntimeError, match=r"call bind\(secret\)"):
            tokens.decode(valid_elsewhere)

    def test_decode_or_none_is_none(self) -> None:
        assert (
            DeferredJWTUtils().decode_or_none(JWTUtils(KEY).encode({"sub": "u"}))
            is None
        )


class TestAfterTheBind:
    """A bound instance is a :class:`JWTUtils` with that key."""

    def test_whoever_captured_the_instance_sees_the_key(self) -> None:
        tokens = DeferredJWTUtils(issuer="orders", default_ttl=timedelta(minutes=5))
        captured: JWTUtils = tokens
        tokens.bind(KEY)
        assert tokens.is_bound is True
        token = captured.encode({"sub": "u1"})
        claims = JWTUtils(KEY, issuer="orders").decode(token)
        assert (claims["sub"], claims["exp"] - claims["iat"]) == ("u1", 300)
        assert captured.decode_or_none(token) == claims

    def test_the_refusals_are_the_ones_of_jwt_utils(self) -> None:
        tokens = DeferredJWTUtils()
        tokens.bind(KEY)
        with pytest.raises(InvalidTokenError):
            tokens.decode(JWTUtils(OTHER_KEY).encode({"sub": "u1"}))
        with pytest.raises(ExpiredTokenError):
            tokens.decode(tokens.encode({"sub": "u1"}, ttl=timedelta(0)))

    def test_binding_again_replaces_the_key(self) -> None:
        tokens = DeferredJWTUtils()
        tokens.bind(KEY)
        old = tokens.encode({"sub": "u1"})
        tokens.bind(OTHER_KEY)
        assert tokens.decode_or_none(old) is None
        assert tokens.decode(tokens.encode({"sub": "u1"}))["sub"] == "u1"

    @pytest.mark.parametrize("secret", ["", "   "])
    def test_an_empty_key_is_refused(self, secret: str) -> None:
        tokens = DeferredJWTUtils()
        with pytest.raises(ValueError, match="must not be empty"):
            tokens.bind(secret)
        assert tokens.is_bound is False


class TestTheKeyDoesNotLeak:
    """The key is in neither the ``repr`` nor a refusal."""

    def test_repr_and_error_messages(self) -> None:
        tokens = DeferredJWTUtils()
        tokens.bind(KEY)
        with pytest.raises(InvalidTokenError) as caught:
            tokens.decode("lixo")
        assert KEY not in repr(tokens)
        assert KEY not in f"{caught.value!r} {caught.value.__cause__!r}"


def test_without_pyjwt_the_error_names_the_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The missing extra shows up where the instance is built."""
    monkeypatch.setitem(sys.modules, "jwt", None)
    with pytest.raises(ImportError, match=r"tempest-common\[jwt\]"):
        DeferredJWTUtils()
