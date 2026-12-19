"""``constant_time_equal`` gives the answer of ``==`` for any characters."""

from __future__ import annotations

import pytest

from tempest_common.security import constant_time_equal


class TestConstantTimeEqual:
    @pytest.mark.parametrize(
        ("left", "right", "expected"),
        [
            ("abc", "abc", True),
            ("abc", "abd", False),
            ("café", "café", True),
            ("café", "cafe", False),
            ("é", "b", False),
            ("\ud800", "\ud800", True),
            ("\ud800", "x", False),
        ],
    )
    def test_matches_string_equality(
        self, left: str, right: str, expected: bool
    ) -> None:
        assert constant_time_equal(left, right) is expected

    def test_non_ascii_does_not_raise(self) -> None:
        """``hmac.compare_digest`` on two non-ASCII ``str`` raises; this does not."""
        import hmac

        with pytest.raises(TypeError):
            hmac.compare_digest("é", "b")
        assert constant_time_equal("é", "b") is False
