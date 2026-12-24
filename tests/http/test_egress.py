"""Tests for the egress policy in ``tempest_common.http``.

The address table is the one ``tempest-fastapi-sdk`` pins in
``tests/api/test_outbound_webhooks_egress.py``.
"""

from __future__ import annotations

from collections.abc import Sequence

import httpx
import pytest

from tempest_common.http import (
    NonPublicAddressError,
    is_public_address,
    pin_public_address,
    system_resolver,
    tls_name_matches,
)


def _resolver(answer: Sequence[str]):  # noqa: ANN202
    """Build a resolver that returns ``answer`` for any host.

    Args:
        answer (Sequence[str]): Addresses to return.

    Returns:
        Callable: The async resolver.
    """

    async def resolve(_host: str) -> Sequence[str]:
        return answer

    return resolve


class TestIsPublicAddress:
    @pytest.mark.parametrize(
        "address",
        [
            "127.0.0.1",
            "10.0.0.1",
            "192.168.1.1",
            "169.254.169.254",
            "100.64.0.1",
            "0.0.0.0",
            "224.0.0.1",
            "::1",
            "fc00::1",
            "fe80::1%eth0",
            "64:ff9b::a9fe:a9fe",
            "64:ff9b::7f00:1",
            "64:ff9b:1::7f00:1",
            "::ffff:0:127.0.0.1",
            "::ffff:0:8.8.8.8",
            "4000::1",
            "e000::1",
            "2001:0:7f00:1::",
            "2002:7f00:1::",
            "::127.0.0.1",
            "::a9fe:a9fe",
            "::8.8.8.8",
            "fec0::1",
            "feff::1",
            "::ffff:127.0.0.1",
            "::ffff:169.254.169.254",
        ],
    )
    def test_internal_addresses_are_refused(self, address: str) -> None:
        assert is_public_address(address) is False

    @pytest.mark.parametrize(
        "address", ["64:ff9b::808:808", "::ffff:8.8.8.8", "2606:4700::1111", "8.8.8.8"]
    )
    def test_public_addresses_stay_public(self, address: str) -> None:
        assert is_public_address(address) is True

    def test_a_name_is_not_an_address(self) -> None:
        with pytest.raises(ValueError):
            is_public_address("example.com")


class TestPinPublicAddress:
    async def test_public_literal_needs_no_pin(self) -> None:
        assert await pin_public_address("8.8.8.8", _resolver([])) is None

    async def test_private_literal_is_refused_as_literal(self) -> None:
        with pytest.raises(NonPublicAddressError) as caught:
            await pin_public_address("127.0.0.1", _resolver([]))
        assert caught.value.literal is True
        assert caught.value.host == "127.0.0.1"

    async def test_name_is_pinned_to_its_first_address(self) -> None:
        pinned = await pin_public_address(
            "example.test", _resolver(["93.184.216.34", "93.184.216.35"])
        )
        assert pinned == "93.184.216.34"

    async def test_one_private_address_in_the_answer_refuses_the_name(self) -> None:
        with pytest.raises(NonPublicAddressError) as caught:
            await pin_public_address(
                "rebind.test", _resolver(["93.184.216.34", "10.0.0.5"])
            )
        assert caught.value.literal is False

    async def test_empty_answer_is_refused(self) -> None:
        with pytest.raises(NonPublicAddressError):
            await pin_public_address("nothing.test", _resolver([]))

    @pytest.mark.parametrize("host", ["127.1", "2130706433", "0x7f000001"])
    async def test_short_loopback_spellings_go_through_the_resolver(
        self, host: str
    ) -> None:
        with pytest.raises(NonPublicAddressError):
            await pin_public_address(host, system_resolver)


class TestTlsNameMatches:
    def test_a_transport_without_tls_info_matches(self) -> None:
        response = httpx.Response(200)
        assert tls_name_matches(response, "example.test") is True

    def test_a_session_for_another_name_does_not_match(self) -> None:
        class _Ssl:
            server_hostname = "other.test"

        class _Stream:
            def get_extra_info(self, name: str) -> object:
                return _Ssl() if name == "ssl_object" else None

        response = httpx.Response(200, extensions={"network_stream": _Stream()})
        assert tls_name_matches(response, "example.test") is False
        assert tls_name_matches(response, "other.test") is True
