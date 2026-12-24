"""Display masks for Brazilian identifiers.

A mask shows just enough of one known value for a person to recognize it.
Hiding whatever shows up inside a free text is
:class:`~tempest_common.br.BrazilianRedactionPolicy`'s job.
"""

from __future__ import annotations


def mask_pix_key(key: str) -> str:
    """Hide most of a Pix key, for a log line.

    Args:
        key (str): The key.

    Returns:
        str: The first two and the last two characters around ``***``; a key
        of six characters or fewer becomes ``***``.
    """
    if len(key) <= 6:
        return "***"
    return f"{key[:2]}***{key[-2:]}"


__all__: list[str] = [
    "mask_pix_key",
]
