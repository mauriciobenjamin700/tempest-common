"""Reusable ``Annotated`` field types that bake a validation rule into the type.

``CentsField``, ``PercentField``, ``SlugField``, ``RawTextField`` and the rest
read as *what the field is* instead of repeating ``Field(ge=0, ...)``;
:func:`image_media_type_field` narrows an :class:`ImageMediaTypeEnum` field to
the types a schema stores.
"""

from tempest_common.fields.types import AllowedImageMediaTypes as AllowedImageMediaTypes
from tempest_common.fields.types import CentsField as CentsField
from tempest_common.fields.types import CollapsedStrField as CollapsedStrField
from tempest_common.fields.types import DecimalPercentField as DecimalPercentField
from tempest_common.fields.types import DecimalRatioField as DecimalRatioField
from tempest_common.fields.types import HexColorField as HexColorField
from tempest_common.fields.types import LatitudeField as LatitudeField
from tempest_common.fields.types import LocaleField as LocaleField
from tempest_common.fields.types import LongitudeField as LongitudeField
from tempest_common.fields.types import NonEmptyStrField as NonEmptyStrField
from tempest_common.fields.types import NonNegativeFloatField as NonNegativeFloatField
from tempest_common.fields.types import NonNegativeIntField as NonNegativeIntField
from tempest_common.fields.types import OptionalTextField as OptionalTextField
from tempest_common.fields.types import PercentField as PercentField
from tempest_common.fields.types import PortField as PortField
from tempest_common.fields.types import PositiveFloatField as PositiveFloatField
from tempest_common.fields.types import PositiveIntField as PositiveIntField
from tempest_common.fields.types import PriceField as PriceField
from tempest_common.fields.types import RatingField as RatingField
from tempest_common.fields.types import RatioField as RatioField
from tempest_common.fields.types import RawTextField as RawTextField
from tempest_common.fields.types import (
    SignedDecimalRatioField as SignedDecimalRatioField,
)
from tempest_common.fields.types import SlugField as SlugField
from tempest_common.fields.types import blank_text_as_none as blank_text_as_none
from tempest_common.fields.types import collapse_whitespace as collapse_whitespace
from tempest_common.fields.types import image_media_type_field as image_media_type_field

__all__: list[str] = [
    "AllowedImageMediaTypes",
    "CentsField",
    "CollapsedStrField",
    "DecimalPercentField",
    "DecimalRatioField",
    "HexColorField",
    "LatitudeField",
    "LocaleField",
    "LongitudeField",
    "NonEmptyStrField",
    "NonNegativeFloatField",
    "NonNegativeIntField",
    "OptionalTextField",
    "PercentField",
    "PortField",
    "PositiveFloatField",
    "PositiveIntField",
    "PriceField",
    "RatingField",
    "RatioField",
    "RawTextField",
    "SignedDecimalRatioField",
    "SlugField",
    "blank_text_as_none",
    "collapse_whitespace",
    "image_media_type_field",
]
