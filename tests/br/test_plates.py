"""Vehicle plates: the old grey plate and Mercosul (tempest-fastapi-sdk#1219)."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

from tempest_common.br import (
    CAR_PLATE_PATTERN,
    CarPlateField,
    is_valid_car_plate,
    normalize_car_plate,
)
from tempest_common.errors import ValidationValueError

VALID: tuple[tuple[str, str], ...] = (
    ("ABC-1234", "ABC-1234"),
    ("ABC1234", "ABC-1234"),
    ("abc1234", "ABC-1234"),
    ("abc 1234", "ABC-1234"),
    ("ABC.1234", "ABC-1234"),
    (" ABC-1234\n", "ABC-1234"),
    ("ABC1D23", "ABC1D23"),
    ("abc1d23", "ABC1D23"),
    ("ABC-1D23", "ABC1D23"),
    ("ABC 1D23", "ABC1D23"),
)
"""``(typed, canonical)``."""

INVALID: tuple[str, ...] = (
    "",
    "   ",
    "ABC",
    "ABC123",
    "ABC12345",
    "AB1234",
    "ABCD123",
    "1234ABC",
    "ABC12D3",
    "ABC1DE3",
    "ABC/1234",
    "ABÇ1234",
    "ABC\u0661234",
    "\u017fBC1234",
)


@pytest.mark.parametrize(("typed", "canonical"), VALID)
def test_valid(typed: str, canonical: str) -> None:
    assert is_valid_car_plate(typed) is True
    assert normalize_car_plate(typed) == canonical
    assert normalize_car_plate(canonical) == canonical
    assert CAR_PLATE_PATTERN.fullmatch(canonical) is not None


@pytest.mark.parametrize("typed", INVALID)
def test_invalid(typed: str) -> None:
    assert is_valid_car_plate(typed) is False
    with pytest.raises(ValidationValueError) as raised:
        normalize_car_plate(typed)
    assert raised.value.code == "INVALID_CAR_PLATE"


class _Vehicle(BaseModel):
    plate: CarPlateField


def test_field() -> None:
    assert _Vehicle(plate="abc1234").plate == "ABC-1234"
    with pytest.raises(ValidationError):
        _Vehicle(plate="ABC12345")
