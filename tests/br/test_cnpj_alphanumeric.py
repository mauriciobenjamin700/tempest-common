"""The alphanumeric CNPJ of July 2026, beside the numeric one (#30).

The expected values are published, not computed here:

* Receita Federal's manual ``manual-dv-cnpj.pdf`` works ``12.ABC.345/01DE-35``
  out by hand, and its FAQ (``cnpj-alfanumerico.pdf``, question 23) prints
  ``AA345678/000A-29`` and ``12.345.678/000A-08``;
* the remaining ones are the test inputs of the reference routines Serpro
  distributes (``cnpj-alfanumerico.zip``: ``TesterValidacao.java``,
  ``test.ts`` and the READMEs).
"""

from __future__ import annotations

import random

import pytest
from pydantic import BaseModel, ValidationError

from tempest_common.br import (
    CNPJ_PATTERN,
    CNPJField,
    CPFOrCNPJField,
    PixKeyField,
    PixKeyType,
    cnpj_check_digits,
    detect_pix_key_type,
    generate_cnpj,
    is_valid_cnpj,
    is_valid_cpf,
    is_valid_cpf_cnpj,
    normalize_cnpj,
    normalize_cpf_cnpj,
    normalize_pix_key,
)
from tempest_common.errors import ValidationValueError

PUBLISHED_VALID: tuple[tuple[str, str], ...] = (
    ("12.ABC.345/01DE-35", "12ABC34501DE35"),
    ("12ABC34501DE35", "12ABC34501DE35"),
    ("AA345678/000A-29", "AA345678000A29"),
    ("12.345.678/000A-08", "12345678000A08"),
    ("1345C3A5000106", "1345C3A5000106"),
    ("R55231B3000757", "R55231B3000757"),
    ("ABCDEFGHIJKL80", "ABCDEFGHIJKL80"),
    ("12.345.678/0001-95", "12345678000195"),
    ("90.021.382/0001-22", "90021382000122"),
    ("90.024.778/000123", "90024778000123"),
    ("90.025.108/0001-21", "90025108000121"),
    ("90.025.255/0001-00", "90025255000100"),
    ("90.024.420/0001-09", "90024420000109"),
    ("90.024.781/0001-47", "90024781000147"),
    ("04.740.714/0001-97", "04740714000197"),
    ("44.108.058/0001-29", "44108058000129"),
    ("90.024.780/0001-00", "90024780000100"),
    ("90.024.779/0001-78", "90024779000178"),
    ("00000000000191", "00000000000191"),
)
"""``(published spelling, canonical form)``."""

PUBLISHED_INVALID: tuple[str, ...] = (
    "",
    "'!@#$%&*-_=+^~",
    "$0123456789ABC",
    "0123456?789ABC",
    "0123456789ABC#",
    "0000000000019",
    "000000000001911",
    "0000000000019L",
    "000000000001P1",
    "00000000000192",
    "ABCDEFGHIJKL81",
    "00000000000000",
    "00.000.000/0000-00",
    "R55231B3000700",
    "90.025.108/000101",
    "90.025.255/0001",
    "90.024.420/0001A2",
)
"""Inputs the Serpro routines answer ``false`` for."""


def _numeric_reference(digits: str) -> bool:
    """Validate a numeric CNPJ the way 0.6.0 did.

    Args:
        digits (str): Fourteen digits.

    Returns:
        bool: Whether 0.6.0 accepted it.
    """
    if len(set(digits)) == 1:
        return False
    first: list[int] = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    for size, weights in ((12, first), (13, [6, *first])):
        rest = sum(int(digits[i]) * weights[i] for i in range(size)) % 11
        if int(digits[size]) != (0 if rest < 2 else 11 - rest):
            return False
    return True


class TestPublishedVectors:
    @pytest.mark.parametrize(("spelling", "canonical"), PUBLISHED_VALID)
    def test_valid(self, spelling: str, canonical: str) -> None:
        assert is_valid_cnpj(spelling) is True
        assert is_valid_cpf_cnpj(spelling) is True
        assert normalize_cnpj(spelling) == canonical
        assert normalize_cpf_cnpj(spelling) == canonical

    @pytest.mark.parametrize("value", PUBLISHED_INVALID)
    def test_invalid(self, value: str) -> None:
        assert is_valid_cnpj(value) is False
        assert is_valid_cpf_cnpj(value) is False
        with pytest.raises(ValidationValueError) as raised:
            normalize_cnpj(value)
        assert raised.value.code == "INVALID_CNPJ"

    @pytest.mark.parametrize(("_spelling", "canonical"), PUBLISHED_VALID)
    def test_check_digits(self, _spelling: str, canonical: str) -> None:
        assert cnpj_check_digits(canonical[:12]) == canonical[12:]


class TestNumericIsUnchanged:
    def test_same_verdict_as_before_on_random_numbers(self) -> None:
        rng = random.Random(30)
        accepted = 0
        for _ in range(5_000):
            digits = f"{rng.randrange(10**14):014d}"
            candidates = (digits, digits[:12] + cnpj_check_digits(digits[:12]))
            for candidate in candidates:
                expected = _numeric_reference(candidate)
                assert is_valid_cnpj(candidate) is expected
                accepted += expected
        assert accepted >= 5_000

    @pytest.mark.parametrize("digit", "0123456789")
    def test_repeated_digit_is_refused(self, digit: str) -> None:
        assert is_valid_cnpj(digit * 14) is False


class TestSpelling:
    def test_lower_case_is_read_as_upper(self) -> None:
        """Serpro's routine refuses it; here it is spelling, like the mask."""
        assert is_valid_cnpj("12.abc.345/01de-35") is True
        assert normalize_cnpj("12abc34501de35") == "12ABC34501DE35"

    def test_the_pattern_is_the_official_upper_case_grammar(self) -> None:
        assert CNPJ_PATTERN.fullmatch("12.ABC.345/01DE-35") is not None
        assert CNPJ_PATTERN.fullmatch("12.abc.345/01de-35") is None

    @pytest.mark.parametrize(
        "value",
        [
            "12ABC34501DE3\u0665",
            "\u0661\u0661222333000181",
            "12\u0391BC34501DE35",
            "\u017f2ABC34501DE35",
        ],
    )
    def test_characters_outside_ascii_are_refused(self, value: str) -> None:
        assert is_valid_cnpj(value) is False

    @pytest.mark.parametrize("position", range(12))
    def test_the_next_character_is_caught(self, position: int) -> None:
        canonical = "12ABC34501DE35"
        changed = chr(ord(canonical[position]) + 1)
        value = canonical[:position] + changed + canonical[position + 1 :]
        assert is_valid_cnpj(value) is False

    def test_modulo_11_does_not_tell_a_from_6(self) -> None:
        """Their values differ by 11, a property of the published rule."""
        assert is_valid_cnpj("12ABC34501DE35") is True
        assert is_valid_cnpj("126BC34501DE35") is True


class TestCheckDigits:
    def test_accepts_the_mask_and_lower_case(self) -> None:
        assert cnpj_check_digits("12.abc.345/01de") == "35"

    @pytest.mark.parametrize(
        "base",
        ["", "12ABC34501D", "12ABC34501DE3", "12ABC34501D#", "000000000000", "é" * 12],
    )
    def test_refuses_anything_that_is_not_a_base(self, base: str) -> None:
        with pytest.raises(ValidationValueError) as raised:
            cnpj_check_digits(base)
        assert raised.value.code == "INVALID_CNPJ"


class TestGenerate:
    def test_numeric_by_default(self) -> None:
        rng = random.Random(1)
        for _ in range(500):
            value = generate_cnpj(rng=rng)
            assert value.isdigit()
            assert is_valid_cnpj(value)

    def test_alphanumeric_always_has_a_letter(self) -> None:
        rng = random.Random(1)
        for _ in range(500):
            value = generate_cnpj(alphanumeric=True, rng=rng)
            assert not value.isdigit()
            assert value[12:].isdigit()
            assert normalize_cnpj(value) == value

    def test_a_seed_reproduces_the_sequence(self) -> None:
        first = generate_cnpj(alphanumeric=True, rng=random.Random(7))
        second = generate_cnpj(alphanumeric=True, rng=random.Random(7))
        assert first == second

    def test_works_without_a_generator(self) -> None:
        assert is_valid_cnpj(generate_cnpj())


class TestPixKey:
    @pytest.mark.parametrize(
        "value",
        [
            "12ABC34501DE35",
            "12.ABC.345/01DE-35",
            "12.abc.345/01de-35",
            " 12 ABC 345 01DE 35 ",
        ],
    )
    def test_alphanumeric_cnpj_is_a_key(self, value: str) -> None:
        assert detect_pix_key_type(value) is PixKeyType.CNPJ
        assert normalize_pix_key(value) == "12ABC34501DE35"

    def test_eleven_digits_inside_a_cnpj_are_not_read_as_a_cpf(self) -> None:
        """Dropping the three letters leaves the digits of a valid CPF."""
        rng = random.Random(30)
        value = ""
        while not is_valid_cpf(value[:2] + value[5:]):
            base = f"{rng.randrange(100):02d}ABC{rng.randrange(10**7):07d}"
            value = base + cnpj_check_digits(base)
        assert detect_pix_key_type(value) is PixKeyType.CNPJ
        assert normalize_pix_key(value) == value

    def test_wrong_check_digits_are_no_key(self) -> None:
        assert detect_pix_key_type("12ABC34501DE36") is None

    @pytest.mark.parametrize(
        ("value", "key_type", "canonical"),
        [
            ("529 982 247 25", PixKeyType.CPF, "52998224725"),
            ("CPF 529.982.247-25", PixKeyType.CPF, "52998224725"),
            ("CNPJ: 11.222.333/0001-81", PixKeyType.CNPJ, "11222333000181"),
        ],
    )
    def test_loose_numeric_spellings_still_work(
        self,
        value: str,
        key_type: PixKeyType,
        canonical: str,
    ) -> None:
        assert detect_pix_key_type(value) is key_type
        assert normalize_pix_key(value) == canonical


class _Schema(BaseModel):
    cnpj: CNPJField
    document: CPFOrCNPJField
    pix: PixKeyField


class TestFields:
    def test_normalize(self) -> None:
        masked = "12.abc.345/01DE-35"
        row = _Schema(cnpj=masked, document=masked, pix=masked)
        assert {row.cnpj, row.document, row.pix} == {"12ABC34501DE35"}

    def test_refuse(self) -> None:
        with pytest.raises(ValidationError) as raised:
            _Schema(cnpj="12ABC34501DE36", document="x", pix="x")
        assert raised.value.error_count() == 3
