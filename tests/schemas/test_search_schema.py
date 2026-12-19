"""``BaseSearchSchema`` mirrors the repository's ``searchable_columns``.

The repository already refuses a column outside its ``searchable_columns``;
the schema turns the same refusal into a validation error before any query
and publishes the accepted set in the OpenAPI schema, the way
``orderable_columns`` does for ``order_by``. Ported from
``tempest-fastapi-sdk``; the endpoint test stays there.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from tempest_common.errors import InvalidInputError
from tempest_common.schemas import DEFAULT_MAX_SEARCH_TERM, BaseSearchSchema


class _ProductSearch(BaseSearchSchema):
    """Search over two declared columns."""

    searchable_columns = frozenset({"name", "sku"})


class _OtherSearch(BaseSearchSchema):
    """A second subclass with its own set."""

    searchable_columns = frozenset({"title"})


class TestValidation:
    def test_listed_fields_pass(self) -> None:
        assert _ProductSearch(q="x", fields=["name", "sku"]).fields == ["name", "sku"]

    def test_empty_fields_default_to_a_list(self) -> None:
        assert _ProductSearch(q="x").fields == []

    def test_an_unlisted_field_is_refused_with_the_repository_envelope(self) -> None:
        with pytest.raises(InvalidInputError) as caught:
            _ProductSearch(q="x", fields=["hashed_password"])
        assert caught.value.details == {
            "field": "hashed_password",
            "allowed": ["name", "sku"],
        }
        assert caught.value.code == "VALIDATION_ERROR"
        assert caught.value.status_code == 422
        assert caught.value.message == "'hashed_password' is not a searchable column"

    def test_without_a_declared_set_any_name_passes(self) -> None:
        assert BaseSearchSchema(q="x", fields=["anything"]).fields == ["anything"]

    @pytest.mark.parametrize("term", ["", "x" * (DEFAULT_MAX_SEARCH_TERM + 1)])
    def test_term_length_is_bounded(self, term: str) -> None:
        with pytest.raises(ValidationError):
            BaseSearchSchema(q=term)


class TestOpenAPI:
    def test_declared_set_is_published_as_an_enum(self) -> None:
        items = _ProductSearch.model_json_schema()["properties"]["fields"]["items"]
        assert items == {"type": "string", "enum": ["name", "sku"]}

    def test_subclasses_do_not_share_the_enum(self) -> None:
        items = _OtherSearch.model_json_schema()["properties"]["fields"]["items"]
        assert items["enum"] == ["title"]
        base = BaseSearchSchema.model_json_schema()["properties"]["fields"]["items"]
        assert "enum" not in base


class TestInheritance:
    def test_a_grandchild_with_its_own_set_does_not_leak(self) -> None:
        class _Child(_ProductSearch):
            searchable_columns = frozenset({"title"})

        class _Grandchild(_Child):
            pass

        def enum(cls: type[BaseSearchSchema]) -> list[str]:
            items: list[str] = cls.model_json_schema()["properties"]["fields"]["items"][
                "enum"
            ]
            return items

        assert enum(_Child) == ["title"]
        assert enum(_Grandchild) == ["title"]
        assert enum(_ProductSearch) == ["name", "sku"]
        assert _Grandchild(q="x", fields=["title"]).fields == ["title"]
        with pytest.raises(InvalidInputError):
            _Grandchild(q="x", fields=["name"])
