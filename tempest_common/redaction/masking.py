"""Display masks: show just enough of a value for a person to recognize it.

For a public receipt, an admin listing, or a log line somebody has to
correlate. Each function takes **one known value** and never raises: anything
empty, ``None`` or malformed comes out as :data:`DISPLAY_MASK`, so a value
that was not what the caller thought is hidden instead of printed.

Free text, where the personal data sits somewhere in the middle, is
:class:`~tempest_common.redaction.RedactionPolicy`'s job.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

from tempest_common.redaction.client_ip import client_network
from tempest_common.text import normalize_unicode

DISPLAY_MASK: Final[str] = "***"
"""What stands for the hidden part, and for a value that cannot be masked."""

NAME_PARTICLES: Final[frozenset[str]] = frozenset(
    {"da", "das", "de", "do", "dos", "e"},
)
"""Portuguese name particles, which would only add noise as initials."""

_EMAIL: Final[re.Pattern[str]] = re.compile(
    r"(?P<first>[^\s@<>\"(),:;\\])[^\s@<>\"(),:;\\]*"
    r"@(?P<domain>(?P<host>\w)[\w-]*(?:\.[\w-]+)*\.(?P<suffix>[\w-]+))",
)
"""One address: a local part, and a domain of at least two labels."""

_IPV4_DISPLAY_PREFIX: Final[int] = 24
"""Bits of an IPv4 address that stay visible."""

_IPV6_DISPLAY_PREFIX: Final[int] = 48
"""Bits of an IPv6 address that stay visible: the site, not the subnet."""


def mask_email(email: str | None, *, mask_domain: bool = False) -> str:
    """Show the first letter of an e-mail address and its domain.

    Args:
        email (str | None): The address.
        mask_domain (bool): Reduce the domain too, to its first letter and
            its last label. Use it when the domain identifies the person,
            as a family or a small company domain does.

    Returns:
        str: ``a***@example.com``, or ``a***@e***.com`` with
        ``mask_domain``. :data:`DISPLAY_MASK` when it is not one address.
    """
    match = _EMAIL.fullmatch((email or "").strip())
    if match is None:
        return DISPLAY_MASK
    domain = match["domain"]
    if mask_domain:
        domain = f"{match['host']}{DISPLAY_MASK}.{match['suffix']}"
    return f"{match['first']}{DISPLAY_MASK}@{domain}"


def _is_name_word(word: str) -> bool:
    """Tell whether a word can be a given name.

    Args:
        word (str): The word.

    Returns:
        bool: ``True`` when it starts with a letter and has only letters,
        combining marks, apostrophes, hyphens and periods.
    """
    return word[0].isalpha() and all(
        unicodedata.category(character)[0] in "LM" or character in "'\u2019-."
        for character in word
    )


def mask_person_name(
    name: str | None,
    *,
    keep_single_name: bool = False,
) -> str:
    """Reduce a full name to the first name plus initials.

    Particles (:data:`NAME_PARTICLES`) are dropped. By default a single word
    is not shown whole, because it may be a username or the only thing that
    identifies the person.

    Args:
        name (str | None): The full name.
        keep_single_name (bool): Show a single word whole. Use it when a
            person compares the result with a document, as at a ticket gate,
            and one initial would not be enough. Do not use it when the
            field may hold a username.

    Returns:
        str: ``Maria B. S.`` for ``Maria Benedita dos Santos``; ``M***`` for
        ``Maria``, or ``Maria`` with ``keep_single_name``.
        :data:`DISPLAY_MASK` when there is no name to show, such as a first
        word with digits or ``@``.
    """
    words = [
        word
        for word in normalize_unicode(name or "").split()
        if word.lower() not in NAME_PARTICLES
    ]
    if not words or not _is_name_word(words[0]):
        return DISPLAY_MASK
    initials = [
        next(character for character in word if character.isalpha()).upper()
        for word in words[1:]
        if any(character.isalpha() for character in word)
    ]
    if not initials:
        if keep_single_name:
            return words[0]
        return f"{words[0][0].upper()}{DISPLAY_MASK}"
    return " ".join([words[0], *(f"{initial}." for initial in initials)])


def mask_ip(ip: str | None) -> str:
    """Show the network of an address: ``/24`` of an IPv4, ``/48`` of an IPv6.

    Args:
        ip (str | None): The address, as text.

    Returns:
        str: ``203.0.113.0/24`` for ``203.0.113.45``.
        :data:`DISPLAY_MASK` when it is not exactly one address.
    """
    network = client_network(
        ip,
        ipv4_prefix=_IPV4_DISPLAY_PREFIX,
        ipv6_prefix=_IPV6_DISPLAY_PREFIX,
    )
    return DISPLAY_MASK if network is None else str(network)


__all__: list[str] = [
    "DISPLAY_MASK",
    "NAME_PARTICLES",
    "mask_email",
    "mask_ip",
    "mask_person_name",
]
