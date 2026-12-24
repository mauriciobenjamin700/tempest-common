"""CNPJ check digits, numeric and alphanumeric, and a generator for tests.

Since July 2026 Receita Federal issues CNPJs whose first twelve positions may
hold letters (Instrução Normativa RFB 2.229/2024, amending 2.119/2022). The
length, the mask and the two **numeric** check digits stay, and a CNPJ issued
before is still valid as it is.

The rule, as published in
https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/documentos-tecnicos/cnpj/manual-dv-cnpj.pdf:
each character is worth its ASCII code minus 48 (``0``-``9`` keep their value,
``A`` is 17, ``Z`` is 42); the weights 2 to 9 are distributed from right to
left, starting over after the eighth character; the digit is 11 minus the
remainder of the sum by 11, or ``0`` when that remainder is 0 or 1. The second
digit repeats it with the first one appended. For a digits-only base this is
the same arithmetic as before.

Every letter from A to Z counts: the FAQ
(https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/perguntas-e-respostas/cnpj/cnpj-alfanumerico.pdf,
question 45) asks systems not to encode the combinations Receita avoids.

Modulo 11 does not see a swap between two characters whose values differ by a
multiple of 11, such as ``6`` (6) and ``A`` (17), so valid check digits are a
weaker proof of correct typing here than on a digits-only number.
"""

from __future__ import annotations

import random
import re
import string
from typing import Final

from tempest_common.errors import ValidationValueError

_BASE_LENGTH: Final[int] = 12
"""Positions before the check digits: root (8) plus order (4)."""

_BASE_PATTERN: Final[re.Pattern[str]] = re.compile(r"[0-9A-Z]{12}")
"""A CNPJ without mask and without check digits."""

_MASK: Final[re.Pattern[str]] = re.compile(r"[./-]")
"""The punctuation of ``00.000.000/0000-00``."""

_WEIGHTS: Final[tuple[int, ...]] = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
"""Weights of the second digit; the first one uses the last twelve."""

_ASCII_ZERO: Final[int] = 48
"""``ord("0")``, subtracted from every character's code."""


def strip_cnpj_mask(value: str) -> str:
    """Drop the punctuation of a CNPJ and put its letters in upper case.

    Args:
        value (str): The CNPJ, masked or not. Not validated.

    Returns:
        str: ``value`` without ``.``, ``/`` and ``-``, in upper case.
    """
    return _MASK.sub("", value).upper()


def _check_digit(characters: str) -> str:
    """Compute the check digit that follows ``characters``.

    Args:
        characters (str): The base, or the base plus the first digit.

    Returns:
        str: One digit.
    """
    weights = _WEIGHTS[len(_WEIGHTS) - len(characters) :]
    rest = (
        sum(
            (ord(character) - _ASCII_ZERO) * weight
            for character, weight in zip(characters, weights, strict=True)
        )
        % 11
    )
    return str(0 if rest < 2 else 11 - rest)


def cnpj_check_digits(base: str) -> str:
    """Compute the two check digits of a CNPJ base.

    Args:
        base (str): The first twelve positions, digits or letters, with or
            without the mask (``12.ABC.345/01DE``). Lower case is read as
            upper case.

    Returns:
        str: The two digits, ``"35"`` for the example above.

    Raises:
        ValueError: If ``base`` is not twelve ASCII letters or digits, or is
            all zeros, which Receita does not issue.
    """
    canonical = strip_cnpj_mask(base) if base.isascii() else ""
    if not _BASE_PATTERN.fullmatch(canonical) or set(canonical) == {"0"}:
        raise ValidationValueError("INVALID_CNPJ", "invalid CNPJ base")
    first = _check_digit(canonical)
    return first + _check_digit(canonical + first)


def generate_cnpj(
    *,
    alphanumeric: bool = False,
    rng: random.Random | None = None,
) -> str:
    """Build a CNPJ with valid check digits, for tests and seed data.

    Nothing consults Receita: the number is well formed, and may or may not
    belong to a real company.

    Args:
        alphanumeric (bool): Draw letters too, in the 2026 format. The result
            then has at least one letter; without it, digits only.
        rng (random.Random | None): Source of randomness. Pass a seeded one
            for a reproducible sequence.

    Returns:
        str: Fourteen characters, without mask.
    """
    source = rng if rng is not None else random.Random()
    alphabet = string.digits + string.ascii_uppercase if alphanumeric else string.digits
    base = source.choices(alphabet, k=_BASE_LENGTH)
    if alphanumeric and not any(character.isalpha() for character in base):
        base[source.randrange(_BASE_LENGTH)] = source.choice(string.ascii_uppercase)
    if set(base) == {"0"}:
        base[-1] = "1"
    text = "".join(base)
    return text + cnpj_check_digits(text)


__all__: list[str] = [
    "cnpj_check_digits",
    "generate_cnpj",
    "strip_cnpj_mask",
]
