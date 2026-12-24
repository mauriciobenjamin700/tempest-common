"""Display masks for Brazilian identifiers.

A mask shows just enough of one known value for a person to recognize it.
Hiding whatever shows up inside a free text is
:class:`~tempest_common.br.BrazilianRedactionPolicy`'s job.
"""

from __future__ import annotations

from typing import Final

from tempest_common.br.formatting import format_cpf_cnpj
from tempest_common.br.regex import is_valid_cpf, is_valid_cpf_cnpj
from tempest_common.redaction import DISPLAY_MASK

_CPF_HIDDEN: Final[str] = "***.***."
"""What replaces the first two groups of ``000.000.000-00``."""

_CNPJ_HIDDEN: Final[str] = "**.***.***/"
"""What replaces the first three groups of ``00.000.000/0000-00``."""


def mask_cpf_cnpj(document: str | None) -> str:
    """Show the last two groups of a CPF or CNPJ.

    Args:
        document (str | None): The document, with or without punctuation. The
            alphanumeric CNPJ is accepted.

    Returns:
        str: ``***.***.247-25`` or ``**.***.***/0001-81``.
        :data:`~tempest_common.redaction.DISPLAY_MASK` when it is not a valid
        CPF or CNPJ, check digits included: a value that is not a document
        may be anything, and would have six characters shown.
    """
    value = (document or "").strip()
    if not is_valid_cpf_cnpj(value):
        return DISPLAY_MASK
    hidden = _CPF_HIDDEN if is_valid_cpf(value) else _CNPJ_HIDDEN
    return hidden + format_cpf_cnpj(value)[len(hidden) :]


def mask_pix_key(key: str) -> str:
    """Hide most of a Pix key, for a log line.

    Args:
        key (str): The key.

    Returns:
        str: The first two and the last two characters around ``***``; a key
        of six characters or fewer becomes ``***``.
    """
    if len(key) <= 6:
        return DISPLAY_MASK
    return f"{key[:2]}{DISPLAY_MASK}{key[-2:]}"


__all__: list[str] = [
    "mask_cpf_cnpj",
    "mask_pix_key",
]
