"""Tests for :mod:`tempest_common.security.jwt`.

Ported from ``tempest-fastapi-sdk``'s ``tests/utils/test_jwt.py``.
"""

from __future__ import annotations

import sys
from datetime import timedelta

import pytest

from tempest_common.errors import UnauthorizedError
from tempest_common.security import ExpiredTokenError, InvalidTokenError, JWTUtils

pyjwt = pytest.importorskip("jwt")

SECRET: str = "x" * 32
"""HMAC key at the 32 bytes PyJWT asks of HS256 (shorter keys warn)."""


class TestEncodeDecode:
    def test_round_trip(self) -> None:
        utils = JWTUtils(secret=SECRET)
        payload = utils.decode(utils.encode({"sub": "user-123"}))
        assert payload["sub"] == "user-123"
        assert "iat" in payload
        assert "exp" in payload

    def test_issuer_is_added_and_verified(self) -> None:
        utils = JWTUtils(secret=SECRET, issuer="tempest")
        assert utils.decode(utils.encode({"sub": "user-123"}))["iss"] == "tempest"

    def test_wrong_issuer_raises_invalid(self) -> None:
        token = JWTUtils(secret=SECRET, issuer="tempest").encode({"sub": "u"})
        with pytest.raises(InvalidTokenError):
            JWTUtils(secret=SECRET, issuer="other").decode(token)

    def test_wrong_secret_raises_invalid(self) -> None:
        token = JWTUtils(secret="a" * 32).encode({"sub": "u"})
        with pytest.raises(InvalidTokenError) as caught:
            JWTUtils(secret="b" * 32).decode(token)
        assert type(caught.value) is InvalidTokenError
        assert caught.value.code == "INVALID_TOKEN"
        assert caught.value.status_code == 401
        assert caught.value.message == "Invalid token"
        assert isinstance(caught.value.__cause__, pyjwt.InvalidTokenError)

    def test_malformed_token_raises_invalid(self) -> None:
        with pytest.raises(InvalidTokenError):
            JWTUtils(secret=SECRET).decode("not.a.real.jwt")


class TestExpiry:
    def test_expired_token_raises(self) -> None:
        utils = JWTUtils(secret=SECRET, default_ttl=timedelta(seconds=-1))
        token = utils.encode({"sub": "u"})
        with pytest.raises(ExpiredTokenError) as caught:
            utils.decode(token)
        assert caught.value.code == "TOKEN_EXPIRED"
        assert caught.value.message == "Token expired"

    def test_per_call_ttl_overrides_default(self) -> None:
        utils = JWTUtils(secret=SECRET, default_ttl=timedelta(hours=1))
        token = utils.encode({"sub": "u"}, ttl=timedelta(seconds=-1))
        with pytest.raises(ExpiredTokenError):
            utils.decode(token)

    def test_zero_ttl_is_honoured_not_replaced_by_default(self) -> None:
        """``ttl=timedelta(0)`` is a real value, not "use the default"."""
        utils = JWTUtils(secret=SECRET, default_ttl=timedelta(hours=1))
        token = utils.encode({"sub": "zero"}, ttl=timedelta(0))
        claims = pyjwt.decode(token, options={"verify_signature": False})
        assert claims["exp"] == claims["iat"]
        with pytest.raises(ExpiredTokenError):
            utils.decode(token)


class TestDecodeOrNone:
    def test_returns_payload_on_success(self) -> None:
        utils = JWTUtils(secret=SECRET)
        result = utils.decode_or_none(utils.encode({"sub": "u"}))
        assert result is not None
        assert result["sub"] == "u"

    def test_returns_none_on_invalid(self) -> None:
        assert JWTUtils(secret=SECRET).decode_or_none("garbage") is None

    def test_returns_none_on_expired(self) -> None:
        utils = JWTUtils(secret=SECRET, default_ttl=timedelta(seconds=-1))
        assert utils.decode_or_none(utils.encode({"sub": "u"})) is None


class TestCategories:
    def test_both_are_unauthorized_and_unrelated(self) -> None:
        assert issubclass(InvalidTokenError, UnauthorizedError)
        assert issubclass(ExpiredTokenError, UnauthorizedError)
        assert not issubclass(ExpiredTokenError, InvalidTokenError)


class TestMissingPyJWT:
    def test_missing_pyjwt_names_both_extras(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "jwt", None)
        with pytest.raises(ImportError, match=r"tempest-common\[jwt\]") as info:
            JWTUtils(secret=SECRET)
        assert "tempest-fastapi-sdk[auth]" in str(info.value)
