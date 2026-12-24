"""IP anonymization for metrics (tempest-fastapi-sdk#1216)."""

from __future__ import annotations

import pytest

from tempest_common.redaction import hash_client_ip, normalize_client_ip

SECRET: str = "a-secret-of-the-service"


class TestNormalize:
    @pytest.mark.parametrize(
        ("ip", "normalized"),
        [
            ("203.0.113.45", "203.0.113.45"),
            (" 203.0.113.45\n", "203.0.113.45"),
            ("2001:db8:1:2:aaaa:bbbb:cccc:dddd", "2001:db8:1:2::"),
            ("2001:0DB8:0001:0002::1", "2001:db8:1:2::"),
            ("::ffff:203.0.113.45", "203.0.113.45"),
            ("::ffff:cb00:712d", "203.0.113.45"),
            ("fe80::1%eth0", "fe80::"),
        ],
    )
    def test_cuts_only_ipv6(self, ip: str, normalized: str) -> None:
        assert normalize_client_ip(ip) == normalized

    def test_prefix_is_configurable(self) -> None:
        ip = "2001:db8:1:2:3:4:5:6"
        assert normalize_client_ip(ip, ipv6_prefix=48) == "2001:db8:1::"
        assert normalize_client_ip(ip, ipv6_prefix=128) == ip

    @pytest.mark.parametrize("value", [None, "", "unknown", "1.2.3", "1.2.3.4:80"])
    def test_not_an_address(self, value: str | None) -> None:
        assert normalize_client_ip(value) is None

    @pytest.mark.parametrize("prefix", [0, -1, 129])
    def test_impossible_prefix(self, prefix: int) -> None:
        with pytest.raises(ValueError, match="ipv6_prefix"):
            normalize_client_ip("203.0.113.45", ipv6_prefix=prefix)


class TestHash:
    def test_same_64_same_hash(self) -> None:
        first = hash_client_ip("2001:db8:1:2:aaaa::1", SECRET, "visits")
        second = hash_client_ip("2001:db8:1:2:bbbb::2", SECRET, "visits")
        other = hash_client_ip("2001:db8:1:3::1", SECRET, "visits")
        assert first == second
        assert first != other

    def test_mapped_ipv4_is_the_same_visitor(self) -> None:
        """Without unwrapping, every mapped IPv4 falls in one ``/64``."""
        plain = hash_client_ip("203.0.113.45", SECRET, "visits")
        assert hash_client_ip("::ffff:203.0.113.45", SECRET, "visits") == plain
        assert hash_client_ip("::ffff:203.0.113.46", SECRET, "visits") != plain

    def test_purpose_and_secret_change_the_hash(self) -> None:
        hashes = {
            hash_client_ip("203.0.113.45", secret, purpose)
            for secret in (SECRET, "another-secret")
            for purpose in ("visits", "votes", "visits:2026-12-24")
        }
        assert len(hashes) == 6

    def test_bytes_and_text_secrets_agree(self) -> None:
        assert hash_client_ip("203.0.113.45", SECRET, "v") == hash_client_ip(
            "203.0.113.45", SECRET.encode(), "v"
        )

    def test_the_value_is_stable(self) -> None:
        """A stored hash has to match one computed by a later version."""
        assert hash_client_ip("203.0.113.45", SECRET, "visits") == "9a3ede7b6440658b"

    @pytest.mark.parametrize("length", [8, 16, 64])
    def test_length(self, length: int) -> None:
        full = hash_client_ip("203.0.113.45", SECRET, "visits", length=64)
        short = hash_client_ip("203.0.113.45", SECRET, "visits", length=length)
        assert full is not None
        assert short == full[:length]

    def test_default_length(self) -> None:
        assert len(hash_client_ip("203.0.113.45", SECRET, "visits") or "") == 16

    @pytest.mark.parametrize("value", [None, "", "unknown"])
    def test_not_an_address(self, value: str | None) -> None:
        assert hash_client_ip(value, SECRET, "visits") is None

    @pytest.mark.parametrize("length", [0, 7, 65])
    def test_length_out_of_range(self, length: int) -> None:
        with pytest.raises(ValueError, match="length"):
            hash_client_ip("203.0.113.45", SECRET, "visits", length=length)

    @pytest.mark.parametrize(("secret", "purpose"), [("", "v"), (b"", "v"), ("s", "")])
    def test_empty_secret_or_purpose(self, secret: str | bytes, purpose: str) -> None:
        with pytest.raises(ValueError, match="must not be empty"):
            hash_client_ip(None, secret, purpose)
