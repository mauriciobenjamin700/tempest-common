"""``orderable_columns`` and ``max_page_size`` on the pagination filters.

Issue #295: ``order_by`` was a free ``str`` and ``page_size`` had no ceiling,
so a public listing was a sort oracle and a single request could read the
whole table. These tests pin the schema half of the fix at the model; the
FastAPI half (``Depends()`` and ``Annotated[..., Query()]``) stays in
``tempest-fastapi-sdk``'s suite. Ported from it.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import Field, ValidationError

from tempest_common.errors import InvalidInputError
from tempest_common.schemas import (
    DEFAULT_MAX_CURSOR_LIMIT,
    DEFAULT_MAX_PAGE_SIZE,
    BasePaginationFilterSchema,
    CompactPaginationFilterSchema,
    CursorPaginationFilterSchema,
    OrderByNotAllowedError,
)


class _ProducerFilter(BasePaginationFilterSchema):
    orderable_columns = frozenset({"created_at", "name"})
    max_page_size = 200


class _Uncapped(BasePaginationFilterSchema):
    max_page_size = None


class _Child(_ProducerFilter):
    """Inherits both guards without redeclaring them."""


class _CompactCapped(CompactPaginationFilterSchema):
    max_page_size = 30


class _OwnBound(BasePaginationFilterSchema):
    """Redeclares ``page_size`` without ``max_page_size`` — keeps its bound."""

    page_size: int = Field(default=20, ge=1, le=250)


class _CursorFilter(CursorPaginationFilterSchema):
    orderable_columns = frozenset({"created_at", "score"})
    max_limit = 50


def _page_size_error(schema: type[Any], value: int, key: str = "page_size") -> Any:
    with pytest.raises(ValidationError) as exc:
        schema.model_validate({key: value})
    return exc.value.errors()[0]


class TestPageSizeCeiling:
    def test_default_ceiling_is_100(self) -> None:
        assert DEFAULT_MAX_PAGE_SIZE == 100
        assert BasePaginationFilterSchema(page_size=100).page_size == 100
        error = _page_size_error(BasePaginationFilterSchema, 101)
        assert error["type"] == "less_than_equal"
        assert error["ctx"] == {"le": 100}

    def test_subclass_raises_the_ceiling(self) -> None:
        assert _ProducerFilter(page_size=200).page_size == 200
        assert _page_size_error(_ProducerFilter, 201)["ctx"] == {"le": 200}

    def test_subclass_ceiling_does_not_leak_to_the_base(self) -> None:
        assert _page_size_error(BasePaginationFilterSchema, 150)["ctx"] == {"le": 100}

    def test_ceiling_is_inherited(self) -> None:
        assert _Child(page_size=200).page_size == 200
        assert _page_size_error(_Child, 201)["ctx"] == {"le": 200}

    def test_none_removes_the_ceiling(self) -> None:
        assert _Uncapped(page_size=10**6).page_size == 10**6

    def test_lower_bound_survives_the_rewrite(self) -> None:
        assert _page_size_error(_ProducerFilter, 0)["type"] == "greater_than_equal"

    def test_compact_schema_keeps_the_alias(self) -> None:
        assert _CompactCapped.model_validate({"size": 30}).page_size == 30
        error = _page_size_error(_CompactCapped, 31, key="size")
        assert error["ctx"] == {"le": 30}
        assert error["loc"] == ("size",)

    def test_compact_default_ceiling(self) -> None:
        error = _page_size_error(CompactPaginationFilterSchema, 101, key="size")
        assert error["ctx"] == {"le": 100}

    def test_redeclared_field_keeps_its_own_bound(self) -> None:
        assert _OwnBound(page_size=250).page_size == 250
        assert _page_size_error(_OwnBound, 251)["ctx"] == {"le": 250}

    def test_json_schema_publishes_the_maximum(self) -> None:
        schema = _ProducerFilter.model_json_schema()
        assert schema["properties"]["page_size"]["maximum"] == 200


class TestOrderableColumns:
    def test_undeclared_accepts_any_value(self) -> None:
        schema = BasePaginationFilterSchema(order_by="hashed_password")
        assert schema.order_by == "hashed_password"

    def test_declared_column_passes(self) -> None:
        assert _ProducerFilter(order_by="name").order_by == "name"

    def test_unlisted_column_is_refused(self) -> None:
        with pytest.raises(OrderByNotAllowedError) as exc:
            _ProducerFilter(order_by="wallet")
        assert isinstance(exc.value, InvalidInputError)
        assert exc.value.status_code == 422
        assert exc.value.code == "ORDER_BY_NOT_ALLOWED"
        assert exc.value.field == "order_by"
        assert exc.value.order_by == "wallet"
        assert exc.value.message == "Cannot order by this field"
        assert exc.value.details == {
            "order_by": "wallet",
            "allowed": ["created_at", "name"],
        }

    @pytest.mark.parametrize(
        "column",
        ["hashed_password", "wallet", "cpf_cnpj", "email", "id", "Name"],
    )
    def test_refusal_never_lists_a_column_outside_the_set(self, column: str) -> None:
        with pytest.raises(OrderByNotAllowedError) as exc:
            _ProducerFilter(order_by=column)
        assert set(exc.value.details["allowed"]) <= _ProducerFilter.orderable_columns

    @pytest.mark.parametrize("value", ["", "   ", None])
    def test_empty_means_absent(self, value: str | None) -> None:
        assert _ProducerFilter(order_by=value).order_by is None
        assert BasePaginationFilterSchema(order_by=value).order_by is None

    def test_pagination_conditions_carry_the_validated_value(self) -> None:
        conditions = _ProducerFilter(order_by="name").get_pagination_conditions()
        assert conditions["order_by"] == "name"


class TestCursorFilter:
    def test_default_limit_ceiling_is_unchanged(self) -> None:
        assert DEFAULT_MAX_CURSOR_LIMIT == 500
        error = _page_size_error(CursorPaginationFilterSchema, 501, key="limit")
        assert error["ctx"] == {"le": 500}

    def test_max_limit_rewrites_the_bound(self) -> None:
        assert _CursorFilter(limit=50).limit == 50
        assert _page_size_error(_CursorFilter, 51, key="limit")["ctx"] == {"le": 50}

    def test_unlisted_order_by_is_refused(self) -> None:
        with pytest.raises(OrderByNotAllowedError) as exc:
            _CursorFilter(order_by="hashed_password")
        assert exc.value.details["allowed"] == ["created_at", "score"]

    def test_undeclared_cursor_filter_accepts_any(self) -> None:
        assert CursorPaginationFilterSchema(order_by="x").order_by == "x"
