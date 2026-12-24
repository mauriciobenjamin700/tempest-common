"""Tests for ``OptionalTextField``, ``CollapsedStrField`` and their functions."""

from __future__ import annotations

from typing import Annotated

import pytest
from pydantic import BaseModel, BeforeValidator, Field, ValidationError

from tempest_common.fields import (
    CollapsedStrField,
    OptionalTextField,
    blank_text_as_none,
    collapse_whitespace,
)
from tempest_common.schemas import BaseSchema


class AnimalSchema(BaseSchema):
    """A form with an optional nickname and a typed tag."""

    nickname: OptionalTextField = Field(default=None, min_length=2, max_length=5)
    tag: CollapsedStrField = Field(default="A 1", min_length=3, max_length=4)


class PlainModel(BaseModel):
    """The same types without the settings of ``BaseSchema``."""

    nickname: OptionalTextField = None
    tag: CollapsedStrField = "A 1"


def error_types(payload: dict[str, object]) -> list[str]:
    """Return the pydantic error types an ``AnimalSchema`` payload raises.

    Args:
        payload (dict[str, object]): The input.

    Returns:
        list[str]: The error types, in field order.
    """
    with pytest.raises(ValidationError) as caught:
        AnimalSchema.model_validate(payload)
    return [error["type"] for error in caught.value.errors()]


class TestFunctions:
    """The pure functions, outside a schema."""

    @pytest.mark.parametrize("value", ["", " ", "   ", "\t\n", "\u00a0"])
    def test_blank_text_is_none(self, value: str) -> None:
        assert blank_text_as_none(value) is None

    def test_other_text_is_trimmed(self) -> None:
        assert blank_text_as_none("  Mimosa ") == "Mimosa"

    @pytest.mark.parametrize("value", [None, 0, False, b" ", []])
    def test_what_is_not_text_is_untouched(self, value: object) -> None:
        assert blank_text_as_none(value) is value

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("A  12", "A 12"),
            ("  A \t\n 12  ", "A 12"),
            ("A\u00a012", "A 12"),
            ("   ", ""),
            ("A12", "A12"),
        ],
    )
    def test_collapse_whitespace(self, value: str, expected: str) -> None:
        assert collapse_whitespace(value) == expected


class TestOptionalTextField:
    """Blank text means no value."""

    @pytest.mark.parametrize("model", [AnimalSchema, PlainModel])
    @pytest.mark.parametrize("value", ["", "   ", None])
    def test_blank_becomes_none(
        self, model: type[AnimalSchema] | type[PlainModel], value: str | None
    ) -> None:
        assert model.model_validate({"nickname": value}).nickname is None

    @pytest.mark.parametrize("model", [AnimalSchema, PlainModel])
    def test_text_is_trimmed(
        self, model: type[AnimalSchema] | type[PlainModel]
    ) -> None:
        assert model.model_validate({"nickname": " Mimi "}).nickname == "Mimi"

    def test_limits_measure_the_normalized_text(self) -> None:
        padded = AnimalSchema.model_validate({"nickname": "   Mimi   "})
        assert padded.nickname == "Mimi"
        assert error_types({"nickname": "  a  "}) == ["string_too_short"]
        assert error_types({"nickname": "Mimosa"}) == ["string_too_long"]

    def test_what_is_not_text_reaches_the_type_validation(self) -> None:
        assert error_types({"nickname": 3}) == ["string_type"]

    def test_it_holds_on_assignment(self) -> None:
        animal = AnimalSchema(nickname="Mimi")
        animal.nickname = "   "
        assert animal.nickname is None
        with pytest.raises(ValidationError):
            animal.nickname = " a "

    def test_the_json_schema_stays_a_nullable_string(self) -> None:
        schema = AnimalSchema.model_json_schema()["properties"]["nickname"]
        assert schema["anyOf"] == [
            {"maxLength": 5, "minLength": 2, "type": "string"},
            {"type": "null"},
        ]

    def test_a_limit_annotated_before_the_validator_skips_none(self) -> None:
        class Form(BaseModel):
            nickname: Annotated[
                str | None, Field(max_length=4), BeforeValidator(blank_text_as_none)
            ] = None

        assert Form.model_validate({"nickname": "  "}).nickname is None
        assert Form.model_validate({"nickname": " Mimi "}).nickname == "Mimi"
        with pytest.raises(ValidationError):
            Form.model_validate({"nickname": "Mimosa"})

    def test_a_limit_annotated_after_the_type_is_the_documented_trap(self) -> None:
        class Form(BaseModel):
            nickname: Annotated[OptionalTextField, Field(max_length=4)] = None

        with pytest.raises(TypeError, match="max_length"):
            Form.model_validate({"nickname": "  "})


class TestCollapsedStrField:
    """One spelling per typed identifier."""

    @pytest.mark.parametrize("model", [AnimalSchema, PlainModel])
    def test_spaces_collapse(
        self, model: type[AnimalSchema] | type[PlainModel]
    ) -> None:
        assert model.model_validate({"tag": " A   12 "}).tag == "A 12"

    def test_limits_measure_the_collapsed_text(self) -> None:
        assert AnimalSchema.model_validate({"tag": "A          12"}).tag == "A 12"
        assert error_types({"tag": "A    "}) == ["string_too_short"]
        assert error_types({"tag": "A  123"}) == ["string_too_long"]

    def test_limits_inside_annotated_measure_the_same(self) -> None:
        class Form(BaseModel):
            tag: Annotated[CollapsedStrField, Field(min_length=1, max_length=4)]

        assert Form.model_validate({"tag": "A      12"}).tag == "A 12"
        with pytest.raises(ValidationError):
            Form.model_validate({"tag": "   "})

    @pytest.mark.parametrize("value", [3, None])
    def test_what_is_not_text_reaches_the_type_validation(self, value: object) -> None:
        assert error_types({"tag": value}) == ["string_type"]

    def test_it_holds_on_assignment(self) -> None:
        animal = AnimalSchema()
        animal.tag = "B    7"
        assert animal.tag == "B 7"
