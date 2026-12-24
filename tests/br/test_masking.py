"""Display masks for Brazilian identifiers."""

from __future__ import annotations

import pytest

from tempest_common.br import mask_pix_key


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
