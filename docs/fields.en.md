---
description: "Annotated field types with the validation rule built in: CentsField, PercentField, SlugField, RawTextField, OptionalTextField, CollapsedStrField, LocaleField and image_media_type_field."
---

# Fields

A schema that repeats `Field(ge=0)` on every price and a slug regex on every
model scatters the rule. `tempest_common.fields` puts the rule **in the
type**: the field says what it is (`price_cents: CentsField`) and the
validation comes with it.

## Full example

```python
from typing import Annotated

from pydantic import ValidationError

from tempest_common.fields import (
    CentsField,
    LocaleField,
    PercentField,
    RawTextField,
    SlugField,
    image_media_type_field,
)
from tempest_common.media import ImageMediaTypeEnum
from tempest_common.schemas import BaseSchema


class ProductCreateSchema(BaseSchema):
    slug: SlugField
    price_cents: CentsField
    discount: PercentField
    locale: LocaleField
    description: RawTextField
    photo_type: Annotated[
        ImageMediaTypeEnum,
        image_media_type_field(ImageMediaTypeEnum.JPEG, ImageMediaTypeEnum.PNG),
    ]


product: ProductCreateSchema = ProductCreateSchema.model_validate(
    {
        "slug": "cafe-especial",
        "price_cents": 1990,
        "discount": 12.5,
        "locale": "pt_br",
        "description": "  moído na hora\n",
        "photo_type": "IMAGE/JPG",
    }
)
print(product.locale)  # pt-BR
print(repr(product.description))  # '  moído na hora\n'
print(product.photo_type)  # image/jpeg

try:
    ProductCreateSchema.model_validate(
        {
            "slug": "Café Especial",
            "price_cents": -1,
            "discount": 150,
            "locale": "pt-BR",
            "description": "",
            "photo_type": "image/gif",
        }
    )
except ValidationError as error:
    print([item["loc"][0] for item in error.errors()])  # ['slug', 'price_cents', 'discount', 'photo_type']
```

What happened:

1. `LocaleField` accepted `"pt_br"` and stored `pt-BR`.
2. `RawTextField` kept the whitespace `BaseSchema` would strip
   (`str_strip_whitespace=True`): it is the type for content, such as a prompt
   or a streaming chunk.
3. `image_media_type_field` normalized `"IMAGE/JPG"` through
   `ImageMediaTypeEnum` and refused `image/gif`, which is not in the list.
4. Each broken rule became a Pydantic error on its field.

The value goes through `model_validate` because the input is loose (a string
for an enum); with Pydantic's mypy plugin (`init_typed = true`) the
constructor demands the final type.

## The types

| Type | Rule |
| --- | --- |
| `PositiveIntField` / `NonNegativeIntField` | `int > 0` / `int >= 0` |
| `CentsField` | money in cents, `int >= 0` |
| `PortField` | `1..65535` |
| `RatingField` | stars, `0..5` |
| `PositiveFloatField` / `NonNegativeFloatField` | `float > 0` / `float >= 0` |
| `PercentField` / `RatioField` | `0..100` / `0..1` |
| `LatitudeField` / `LongitudeField` | `-90..90` / `-180..180` |
| `PriceField` | `Decimal >= 0`, two places |
| `DecimalRatioField` / `DecimalPercentField` | `Decimal` in `0..1` / `0..100` |
| `SignedDecimalRatioField` | `Decimal <= 1`, may go negative |
| `NonEmptyStrField` | stripped and non-empty |
| `SlugField` | `lower-kebab-case` |
| `RawTextField` | kept as sent |
| `OptionalTextField` | `str` or `None`; blank text becomes `None` |
| `CollapsedStrField` | stripped, with a single space between words |
| `HexColorField` | `#fff` or `#abc123` |
| `LocaleField` | a loose tag becomes a `LocaleEnum` |

## Text from a form

A form sends the optional field nobody filled in as `""`. Stored like that, the
database has two ways of saying "no value". And an identifier typed by hand
arrives with repeated spaces, so `"A  12"` and `"A 12"` become two keys.

```python
from pydantic import Field, ValidationError

from tempest_common.fields import CollapsedStrField, OptionalTextField
from tempest_common.schemas import BaseSchema


class AnimalSchema(BaseSchema):
    tag: CollapsedStrField = Field(min_length=1)
    nickname: OptionalTextField = Field(default=None, min_length=2, max_length=10)


animal: AnimalSchema = AnimalSchema(tag=" A   12 ", nickname="   ")
print(animal)  # tag='A 12' nickname=None

animal.nickname = "  Mimosa  "
print(animal.nickname)  # Mimosa

try:
    AnimalSchema(tag="   ", nickname=" a ")
except ValidationError as error:
    print([(item["loc"][0], item["type"]) for item in error.errors()])  # [('tag', 'string_too_short'), ('nickname', 'string_too_short')]
```

- `min_length` and `max_length` measure the **normalized** text: `" a "` has
  one character.
- Holding on assignment comes from `BaseSchema` (`validate_assignment=True`).
- A value that is not text is not converted: it goes on to type validation.

!!! tip "The limit of `OptionalTextField` goes in `= Field(...)`"
    Written as `Annotated[OptionalTextField, Field(max_length=10)]`, the limit
    runs **after** the conversion and Pydantic raises `TypeError` measuring
    `None`. If you need `Annotated` (in an alias of your own, say), put the
    limit before the validator: `Annotated[str | None, Field(max_length=10),
    BeforeValidator(blank_text_as_none)]`.

The functions also work outside a schema:

```python
from tempest_common.fields import blank_text_as_none, collapse_whitespace

print(blank_text_as_none("   "))  # None
print(collapse_whitespace("  Rua   das\tFlores "))  # Rua das Flores
```

!!! tip "Money with `Decimal`"
    Use the `Decimal*` variants wherever the fraction multiplies money:
    `Decimal * float` raises `TypeError`, and casting one side is what moves
    the cent.

## Recap

- The type carries the rule; the schema stays readable.
- `image_media_type_field(...)` narrows an `ImageMediaTypeEnum` and lists only
  the accepted types in the JSON Schema.
- `OptionalTextField` and `CollapsedStrField` give typed text a single form.
- See also [Media types](media.md) and [Brazil](br.md) (`CPFField`...).
