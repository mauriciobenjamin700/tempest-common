"""``validate_pix_key`` with a declared type (tempest-fastapi-sdk#1219).

Eleven digits whose third one is ``9`` have the shape of a mobile number, and
may also be a valid CPF. The user's declared type decides between the two.
"""

from __future__ import annotations

import pytest

from tempest_common.br import (
    PixKeyType,
    is_valid_cpf,
    is_valid_mobile_phone_br,
    normalize_pix_key,
    validate_pix_key,
)
from tempest_common.errors import ValidationValueError

AMBIGUOUS: str = "52998224725"
"""A valid CPF that is also the mobile number (52) 99822-4725."""

EVP: str = "123E4567-E89B-12D3-A456-426614174000"


def test_the_ambiguous_value_is_both() -> None:
    assert is_valid_cpf(AMBIGUOUS)
    assert is_valid_mobile_phone_br(AMBIGUOUS)


@pytest.mark.parametrize(
    ("key", "declared_type", "canonical"),
    [
        (AMBIGUOUS, None, "52998224725"),
        (AMBIGUOUS, PixKeyType.CPF, "52998224725"),
        (AMBIGUOUS, PixKeyType.PHONE, "+5552998224725"),
        ("529.982.247-25", PixKeyType.CPF, "52998224725"),
        ("11988887777", PixKeyType.PHONE, "+5511988887777"),
        ("(11) 98888-7777", PixKeyType.PHONE, "+5511988887777"),
        (" 5511988887777 ", PixKeyType.PHONE, "+5511988887777"),
        ("+55 (11) 98888-7777", PixKeyType.PHONE, "+5511988887777"),
        ("+5511988887777", PixKeyType.PHONE, "+5511988887777"),
        ("+5511988887777", None, "+5511988887777"),
        ("11.222.333/0001-81", PixKeyType.CNPJ, "11222333000181"),
        ("12.abc.345/01de-35", PixKeyType.CNPJ, "12ABC34501DE35"),
        ("ANA@Example.com", PixKeyType.EMAIL, "ana@example.com"),
        (EVP, PixKeyType.RANDOM, EVP.lower()),
    ],
)
def test_valid(key: str, declared_type: PixKeyType | None, canonical: str) -> None:
    assert validate_pix_key(key, declared_type) == canonical


@pytest.mark.parametrize(
    ("key", "declared_type"),
    [
        ("11988887777", None),
        ("11988887777", PixKeyType.CPF),
        ("11222333000181", PixKeyType.CPF),
        (AMBIGUOUS, PixKeyType.CNPJ),
        (AMBIGUOUS, PixKeyType.EMAIL),
        (AMBIGUOUS, PixKeyType.RANDOM),
        ("ana@example.com", PixKeyType.PHONE),
        ("+5511988887777", PixKeyType.CPF),
        ("+1 415 555 2671", PixKeyType.PHONE),
        ("12345", PixKeyType.PHONE),
        ("(11) 3222-1234", PixKeyType.PHONE),
        ("+551132221234", PixKeyType.PHONE),
        ("551132221234", PixKeyType.PHONE),
        (EVP, PixKeyType.EMAIL),
        ("", PixKeyType.PHONE),
        ("9" * 100_000, PixKeyType.PHONE),
        ("garbage", None),
    ],
)
def test_refused(key: str, declared_type: PixKeyType | None) -> None:
    with pytest.raises(ValidationValueError) as raised:
        validate_pix_key(key, declared_type)
    assert raised.value.code == "INVALID_PIX_KEY"
    assert key[:50] not in str(raised.value) or not key


@pytest.mark.parametrize("key", [AMBIGUOUS, "ana@example.com", EVP, "12ABC34501DE35"])
def test_without_a_type_it_is_normalize_pix_key(key: str) -> None:
    assert validate_pix_key(key) == normalize_pix_key(key)


class TestAmbiguousPhone:
    """tempest-fastapi-sdk#1286: the declared type may be the mistake."""

    @pytest.mark.parametrize("key", [AMBIGUOUS, "(52) 99822-4725"])
    def test_refused_with_a_code_of_its_own(self, key: str) -> None:
        with pytest.raises(ValidationValueError) as raised:
            validate_pix_key(key, PixKeyType.PHONE, ambiguous_phone="refuse")

        assert raised.value.code == "AMBIGUOUS_PIX_PHONE_KEY"
        assert AMBIGUOUS not in str(raised.value)

    @pytest.mark.parametrize(
        ("key", "canonical"),
        [
            (f"+55{AMBIGUOUS}", f"+55{AMBIGUOUS}"),
            (f"55{AMBIGUOUS}", f"+55{AMBIGUOUS}"),
            ("+55 (52) 99822-4725", f"+55{AMBIGUOUS}"),
            ("(11) 98888-7777", "+5511988887777"),
        ],
    )
    def test_the_country_code_settles_it(self, key: str, canonical: str) -> None:
        assert (
            validate_pix_key(key, PixKeyType.PHONE, ambiguous_phone="refuse")
            == canonical
        )

    def test_the_other_types_ignore_it(self) -> None:
        assert (
            validate_pix_key(AMBIGUOUS, PixKeyType.CPF, ambiguous_phone="refuse")
            == AMBIGUOUS
        )

    def test_a_landline_without_a_declared_type_still_passes(self) -> None:
        assert validate_pix_key("+551132221234") == "+551132221234"
