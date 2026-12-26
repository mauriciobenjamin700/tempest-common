"""Every published example validates in its field (tempest-fastapi-sdk#1285)."""

from __future__ import annotations

import pytest

from tempest_common.schemas import (
    BasePaginationFilterSchema,
    CursorPaginationFilterSchema,
)


@pytest.mark.parametrize(
    ("ceiling", "examples"),
    [
        (100, [10, 20, 50]),
        (50, [10, 20, 50]),
        (31, [10, 20]),
        (10, [10]),
        (5, [5]),
        (None, [10, 20, 50]),
    ],
)
def test_page_size_examples_respect_the_ceiling(
    ceiling: int | None, examples: list[int]
) -> None:
    page = type("Page", (BasePaginationFilterSchema,), {"max_page_size": ceiling})
    published = page.model_json_schema()["properties"]["page_size"]["examples"]

    assert published == examples
    for example in published:
        assert page(page_size=example).page_size == example


@pytest.mark.parametrize("ceiling", [1, 7, 25, 60, 500, None])
def test_limit_examples_respect_the_ceiling(ceiling: int | None) -> None:
    page = type("Page", (CursorPaginationFilterSchema,), {"max_limit": ceiling})
    published = page.model_json_schema()["properties"]["limit"]["examples"]

    assert published
    for example in published:
        assert page(limit=example).limit == example


def test_the_base_keeps_its_examples() -> None:
    type("Page", (BasePaginationFilterSchema,), {"max_page_size": 5})
    published = BasePaginationFilterSchema.model_json_schema()["properties"]

    assert published["page_size"]["examples"] == [10, 20, 50]
