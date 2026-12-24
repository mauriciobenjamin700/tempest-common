"""Display masks for Brazilian identifiers."""

from __future__ import annotations

import pytest

from tempest_common.br import mask_cpf_cnpj, mask_pix_key
from tempest_common.redaction import DISPLAY_MASK


class TestMaskPixKey:
    @pytest.mark.parametrize(
        ("key", "masked"),
        [
            ("motorista@example.com", "mo***om"),
            ("12345678909", "12***09"),
            ("1234567", "12***67"),
            ("123456", "***"),
            ("", "***"),
        ],
    )
    def test_shows_only_the_ends(self, key: str, masked: str) -> None:
        assert mask_pix_key(key) == masked


class TestMaskCpfCnpj:
    @pytest.mark.parametrize(
        ("document", "masked"),
        [
            ("52998224725", "***.***.247-25"),
            ("529.982.247-25", "***.***.247-25"),
            (" 529.982.247-25 ", "***.***.247-25"),
            ("11222333000181", "**.***.***/0001-81"),
            ("11.222.333/0001-81", "**.***.***/0001-81"),
            ("12ABC34501DE35", "**.***.***/01DE-35"),
            ("12.abc.345/01de-35", "**.***.***/01DE-35"),
        ],
    )
    def test_shows_the_last_two_groups(self, document: str, masked: str) -> None:
        assert mask_cpf_cnpj(document) == masked

    @pytest.mark.parametrize(
        "value",
        [None, "", "   ", "123", "52998224724", "SENHASECRETA12", "***.***.247-25"],
    )
    def test_anything_else_is_hidden_whole(self, value: str | None) -> None:
        assert mask_cpf_cnpj(value) == DISPLAY_MASK
