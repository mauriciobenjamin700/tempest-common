"""``accepts_keyword`` tells which keywords a callable can take."""

from __future__ import annotations

import inspect
from collections.abc import Callable

import pytest

from tempest_common.introspection import accepts_keyword


def _positional_or_keyword(value: int) -> int:
    return value


def _keyword_only(*, value: int) -> int:
    return value


def _positional_only(value: int, /) -> int:
    return value


def _var_keyword(**kwargs: int) -> int:
    return len(kwargs)


def _var_positional(*args: int) -> int:
    return len(args)


class _Service:
    def handle(self, payload: str, *, locale: str = "pt-BR") -> str:
        return f"{payload}:{locale}"


class TestAcceptsKeyword:
    @pytest.mark.parametrize(
        ("func", "expected"),
        [
            (_positional_or_keyword, True),
            (_keyword_only, True),
            (_positional_only, False),
            (_var_keyword, True),
            (_var_positional, False),
        ],
    )
    def test_parameter_kinds(self, func: Callable[..., object], expected: bool) -> None:
        assert accepts_keyword(func, "value") is expected

    def test_bound_method(self) -> None:
        service = _Service()
        assert accepts_keyword(service.handle, "locale") is True
        assert accepts_keyword(service.handle, "missing") is False

    def test_unreadable_signature_is_false(self) -> None:
        """A signature ``inspect`` cannot read answers ``False`` instead of raising."""

        def unreadable(**kwargs: int) -> int:
            return len(kwargs)

        unreadable.__signature__ = "not a signature"  # type: ignore[attr-defined]
        with pytest.raises((TypeError, ValueError)):
            inspect.signature(unreadable)
        assert accepts_keyword(unreadable, "value") is False
