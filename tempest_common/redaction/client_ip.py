"""Client IP anonymization: cut it to a network, or count it by a keyed hash.

Both ways start at :func:`client_network`, so a display mask and a metric
agree on what an address is: an IPv4-mapped IPv6 address
(``::ffff:203.0.113.45``) is the IPv4 client it carries, an interface scope
(``%eth0``) is dropped, and text that is not exactly one address is ``None``.

Reading the address from a request, behind a trusted proxy header, is the
web framework's side: ``get_client_ip`` in ``tempest-fastapi-sdk``.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
from typing import Final

IPV6_CLIENT_PREFIX: Final[int] = 64
"""Default IPv6 prefix of one client.

A device picks the last 64 bits itself and changes them over time (RFC 8981
temporary addresses), so the whole address is not a stable client.
"""

CLIENT_HASH_LENGTH: Final[int] = 16
"""Default length of :func:`hash_client_ip`, in hexadecimal characters."""

_MIN_HASH_LENGTH: Final[int] = 8
"""Shortest hash accepted: 32 bits."""

_MAX_HASH_LENGTH: Final[int] = 64
"""A whole SHA-256 digest in hexadecimal."""

_KEY_CONTEXT: Final[bytes] = b"tempest_common.client_ip:"
"""Prefix of the derivation input.

Keeps these keys apart from any other HMAC the service computes with the same
secret.
"""


def client_network(
    ip: str | None,
    *,
    ipv4_prefix: int,
    ipv6_prefix: int,
) -> ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    """Return the network an address belongs to.

    Args:
        ip (str | None): The address, as text.
        ipv4_prefix (int): Bits kept of an IPv4 address.
        ipv6_prefix (int): Bits kept of an IPv6 address.

    Returns:
        ipaddress.IPv4Network | ipaddress.IPv6Network | None: The network, or
        ``None`` when ``ip`` is not exactly one address.
    """
    try:
        address = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is None:
            return ipaddress.IPv6Network((int(address), ipv6_prefix), strict=False)
        address = address.ipv4_mapped
    return ipaddress.IPv4Network((int(address), ipv4_prefix), strict=False)


def normalize_client_ip(
    ip: str | None,
    ipv6_prefix: int = IPV6_CLIENT_PREFIX,
) -> str | None:
    """Reduce an address to what identifies one client.

    An IPv4 address stays whole. An IPv6 one loses the bits its device
    chooses, so the same device keeps one value while its suffix rotates.

    The result is still personal data. Use :func:`hash_client_ip` for
    something to store.

    Args:
        ip (str | None): The address, as text.
        ipv6_prefix (int): Bits kept of an IPv6 address, from 1 to 128.

    Returns:
        str | None: ``203.0.113.45``, or ``2001:db8:1:2::`` for any address
        of that ``/64``. ``None`` when ``ip`` is not an address, such as the
        ``"unknown"`` a server without a peer reports.

    Raises:
        ValueError: If ``ipv6_prefix`` is out of range.
    """
    if not 1 <= ipv6_prefix <= 128:
        raise ValueError("ipv6_prefix must be within 1..128")
    network = client_network(ip, ipv4_prefix=32, ipv6_prefix=ipv6_prefix)
    return None if network is None else str(network.network_address)


def hash_client_ip(
    ip: str | None,
    secret: str | bytes,
    purpose: str,
    length: int = CLIENT_HASH_LENGTH,
    *,
    ipv6_prefix: int = IPV6_CLIENT_PREFIX,
) -> str | None:
    """Hash a client address, to count it without storing it.

    HMAC-SHA256 over :func:`normalize_client_ip`, with a key derived from
    ``secret`` and ``purpose``. Two purposes give unrelated hashes of the same
    client, so one table cannot be joined with another; put the date in the
    purpose (``"visits:2026-12-24"``) and one day cannot be joined with the
    next either.

    It is irreversible only for whoever does not have the secret: with it,
    trying the 2**32 IPv4 addresses finds the original. Keep the secret out
    of the database the hashes are in.

    Args:
        ip (str | None): The address, as text.
        secret (str | bytes): The service's secret.
        purpose (str): What the hash is for.
        length (int): Hexadecimal characters returned, from 8 to 64. At the
            default 16 (64 bits), a million clients collide with a
            probability of about 3 in 100 million.
        ipv6_prefix (int): Bits kept of an IPv6 address.

    Returns:
        str | None: The hash, or ``None`` when ``ip`` is not an address, so
        that all the unknown clients do not become one.

    Raises:
        ValueError: If ``secret`` or ``purpose`` is empty, or ``length`` or
            ``ipv6_prefix`` is out of range.
    """
    if not secret:
        raise ValueError("secret must not be empty")
    if not purpose:
        raise ValueError("purpose must not be empty")
    if not _MIN_HASH_LENGTH <= length <= _MAX_HASH_LENGTH:
        raise ValueError(
            f"length must be within {_MIN_HASH_LENGTH}..{_MAX_HASH_LENGTH}"
        )
    client = normalize_client_ip(ip, ipv6_prefix)
    if client is None:
        return None
    root = secret.encode() if isinstance(secret, str) else secret
    key = hmac.digest(root, _KEY_CONTEXT + purpose.encode(), hashlib.sha256)
    return hmac.digest(key, client.encode(), hashlib.sha256).hex()[:length]


__all__: list[str] = [
    "CLIENT_HASH_LENGTH",
    "IPV6_CLIENT_PREFIX",
    "client_network",
    "hash_client_ip",
    "normalize_client_ip",
]
