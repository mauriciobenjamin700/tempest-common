"""``format_cpf_cnpj`` (tempest-fastapi-sdk#1219)."""

from __future__ import annotations

import pytest

from tempest_common.br import format_cpf_cnpj
from tempest_common.errors import ValidationValueError


@pytest.mark.parametrize(
    ("value", "formatted"),
    [
        ("52998224725", "529.982.247-25"),
        ("529.982.247-25", "529.982.247-25"),
        ("11222333000181", "11.222.333/0001-81"),
        ("11.222.333/0001-81", "11.222.333/0001-81"),
        ("12ABC34501DE35", "12.ABC.345/01DE-35"),
        ("12abc34501de35", "12.ABC.345/01DE-35"),
    ],
)
def test_masks_a_valid_document(value: str, formatted: str) -> None:
    assert format_cpf_cnpj(value) == formatted


@pytest.mark.parametrize(
    "value",
    ["", "123", "52998224724", "11222333000180", "12ABC34501DE36", "11111111111"],
)
def test_refuses_an_invalid_document(value: str) -> None:
    with pytest.raises(ValidationValueError) as raised:
        format_cpf_cnpj(value)
    assert raised.value.code == "INVALID_CPF_CNPJ"
