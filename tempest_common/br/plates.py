"""Brazilian vehicle plates: the old format and Mercosul.

The old plate is three letters and four digits, written ``ABC-1234``. The
Mercosul one has a letter in the second numeric position and no hyphen,
``ABC1D23``. Those two spellings are the canonical ones here, so the same
plate always compares equal in a database column.
"""

from __future__ import annotations

import re
from typing import Annotated, Final

from pydantic import AfterValidator

from tempest_common.errors import ValidationValueError

CAR_PLATE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^(?:[A-Z]{3}-[0-9]{4}|[A-Z]{3}[0-9][A-Z][0-9]{2})$",
)
"""Match a plate in its canonical spelling, ``ABC-1234`` or ``ABC1D23``."""

_SEPARATORS: Final[re.Pattern[str]] = re.compile(r"[\s.-]")
"""What a person types between the letters and the digits."""

_OLD_PLATE: Final[re.Pattern[str]] = re.compile(r"[A-Z]{3}[0-9]{4}")
"""The old format without its hyphen."""


def _canonical_car_plate(value: str) -> str:
    """Rewrite ``value`` in the canonical spelling, without validating it.

    Args:
        value (str): The plate as typed.

    Returns:
        str: Upper case, without separators, and with the hyphen of the old
        format.
    """
    compact = _SEPARATORS.sub("", value)
    if not compact.isascii():
        return compact
    compact = compact.upper()
    if _OLD_PLATE.fullmatch(compact):
        return f"{compact[:3]}-{compact[3:]}"
    return compact


def is_valid_car_plate(value: str) -> bool:
    """Check whether ``value`` is a Brazilian vehicle plate.

    Case, spaces, dots and hyphens do not matter. Only the format is checked:
    a plate has no check digit, and nothing here consults the vehicle
    registry.

    Args:
        value (str): The plate to inspect.

    Returns:
        bool: ``True`` for the old format and for Mercosul.
    """
    return CAR_PLATE_PATTERN.fullmatch(_canonical_car_plate(value)) is not None


def normalize_car_plate(value: str) -> str:
    """Return a vehicle plate in its canonical spelling.

    Args:
        value (str): The plate as typed.

    Returns:
        str: ``ABC-1234`` for the old format, ``ABC1D23`` for Mercosul.

    Raises:
        ValueError: If ``value`` is neither.
    """
    canonical = _canonical_car_plate(value)
    if not CAR_PLATE_PATTERN.fullmatch(canonical):
        raise ValidationValueError("INVALID_CAR_PLATE", "invalid car plate")
    return canonical


CarPlateField = Annotated[str, AfterValidator(normalize_car_plate)]
"""Pydantic field type that validates a plate and keeps the canonical spelling."""


__all__: list[str] = [
    "CAR_PLATE_PATTERN",
    "CarPlateField",
    "is_valid_car_plate",
    "normalize_car_plate",
]
