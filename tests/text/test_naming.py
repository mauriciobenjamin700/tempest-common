"""Tests for :func:`tempest_common.text.to_snake_case`."""

from __future__ import annotations

import pytest

from tempest_common.text import to_snake_case


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("User", "user"),
        ("OrderItem", "order_item"),
        ("OAuthAccount", "o_auth_account"),
        ("HTTPClient", "h_t_t_p_client"),
        ("order_item", "order_item"),
        ("Order2Item", "order2_item"),
        ("", ""),
    ],
)
def test_every_capital_after_the_first_starts_a_word(name: str, expected: str) -> None:
    assert to_snake_case(name) == expected
