"""Tests for reading an accepted token's expiry."""

from __future__ import annotations

import asyncio
import base64
import json
import time
from datetime import timedelta

import pytest

from tempest_common.security import JWTUtils, token_deadline, unverified_jwt_expiry


def _forge(payload: bytes) -> str:
    """Wrap ``payload`` as the middle segment of a JWT-shaped string.

    Args:
        payload (bytes): The raw claims segment.

    Returns:
        str: ``a.<payload>.c``.
    """
    return f"a.{base64.urlsafe_b64encode(payload).decode()}.c"


class TestUnverifiedExpiry:
    """``exp`` is read from a JWT, and nothing else has one."""

    def test_reads_the_exp_claim(self) -> None:
        token = JWTUtils("s" * 32).encode({"sub": "u1"}, ttl=timedelta(minutes=5))
        expiry = unverified_jwt_expiry(token)
        assert expiry is not None
        assert 0 < expiry - time.time() <= 300

    @pytest.mark.parametrize(
        "token",
        [
            pytest.param("opaque-session-token", id="opaque"),
            pytest.param("", id="empty"),
            pytest.param("a.!!!.c", id="bad-base64"),
            pytest.param("a.\xe9.c", id="non-ascii"),
            pytest.param(_forge(b"\xff\xfe"), id="not-utf8"),
            pytest.param(_forge(b"[1]"), id="not-an-object"),
            pytest.param(_forge(json.dumps({"exp": True}).encode()), id="bool-exp"),
            pytest.param(_forge(b'{"exp":"soon"}'), id="text-exp"),
            pytest.param(_forge(b'{"sub":"x"}'), id="no-exp"),
        ],
    )
    def test_no_usable_exp_is_none(self, token: str) -> None:
        assert unverified_jwt_expiry(token) is None


class TestTokenDeadline:
    """The deadline is on the event loop's clock, ready for ``timeout_at``."""

    async def test_the_deadline_is_the_time_left(self) -> None:
        token = JWTUtils("s" * 32).encode({"sub": "u1"}, ttl=timedelta(minutes=5))
        deadline = token_deadline(token)
        assert deadline is not None
        assert 298 < deadline - asyncio.get_running_loop().time() <= 300

    async def test_an_expired_token_closes_at_once(self) -> None:
        token = JWTUtils("s" * 32).encode({"sub": "u1"}, ttl=timedelta(minutes=-5))
        with pytest.raises(TimeoutError):
            async with asyncio.timeout_at(token_deadline(token)):
                await asyncio.sleep(30)

    async def test_a_guest_and_an_opaque_token_have_none(self) -> None:
        assert token_deadline(None) is None
        assert token_deadline("opaque") is None
