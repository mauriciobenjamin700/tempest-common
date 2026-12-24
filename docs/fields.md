---
description: "Tipos de campo Annotated com a regra de validação embutida: CentsField, PercentField, SlugField, RawTextField, OptionalTextField, CollapsedStrField, LocaleField e image_media_type_field."
---

# Campos

Um schema que repete `Field(ge=0)` em todo preço e um regex de slug em todo
modelo espalha a regra. `tempest_common.fields` põe a regra **no tipo**: o
campo diz o que ele é (`price_cents: CentsField`) e a validação vem junto.

## Exemplo completo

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

O que aconteceu:

1. `LocaleField` aceitou `"pt_br"` e guardou `pt-BR`.
2. `RawTextField` manteve os espaços que o `BaseSchema` apararia
   (`str_strip_whitespace=True`): é o tipo de campo de conteúdo, como um
   prompt ou um trecho de streaming.
3. `image_media_type_field` normalizou `"IMAGE/JPG"` pelo
   `ImageMediaTypeEnum` e recusou `image/gif`, que não está na lista.
4. Cada regra quebrada virou um erro do Pydantic no campo dela.

O valor vem do `model_validate` porque a entrada é solta (string para enum);
com o plugin do mypy do Pydantic (`init_typed = true`), o construtor exige o
tipo final.

## Os tipos

| Tipo | Regra |
| --- | --- |
| `PositiveIntField` / `NonNegativeIntField` | `int > 0` / `int >= 0` |
| `CentsField` | dinheiro em centavos, `int >= 0` |
| `PortField` | `1..65535` |
| `RatingField` | estrelas, `0..5` |
| `PositiveFloatField` / `NonNegativeFloatField` | `float > 0` / `float >= 0` |
| `PercentField` / `RatioField` | `0..100` / `0..1` |
| `LatitudeField` / `LongitudeField` | `-90..90` / `-180..180` |
| `PriceField` | `Decimal >= 0`, duas casas |
| `DecimalRatioField` / `DecimalPercentField` | `Decimal` em `0..1` / `0..100` |
| `SignedDecimalRatioField` | `Decimal <= 1`, pode ser negativo |
| `NonEmptyStrField` | aparada e não vazia |
| `SlugField` | `minusculo-com-hifen` |
| `RawTextField` | mantida como veio |
| `OptionalTextField` | `str` ou `None`; texto em branco vira `None` |
| `CollapsedStrField` | aparada, com um espaço só entre as palavras |
| `HexColorField` | `#fff` ou `#abc123` |
| `LocaleField` | tag solta vira `LocaleEnum` |

## Texto vindo de formulário

Um formulário manda o campo opcional que ninguém preencheu como `""`. Se ele
entra assim, o banco passa a ter dois jeitos de dizer "sem valor". E um
identificador digitado à mão chega com espaços repetidos, e `"A  12"` e
`"A 12"` viram duas chaves.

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

- `min_length` e `max_length` medem o texto **já normalizado**: `" a "` tem um
  caractere.
- Valer na atribuição vem do `BaseSchema` (`validate_assignment=True`).
- Valor que não é texto não é convertido: segue para a validação de tipo.

!!! tip "O limite do `OptionalTextField` vai no `= Field(...)`"
    Escrito como `Annotated[OptionalTextField, Field(max_length=10)]`, o limite
    roda **depois** da conversão e o Pydantic levanta `TypeError` ao medir
    `None`. Se precisar do `Annotated` (num alias seu, por exemplo), ponha
    o limite antes do validador: `Annotated[str | None, Field(max_length=10),
    BeforeValidator(blank_text_as_none)]`.

As funções também servem fora de um schema:

```python
from tempest_common.fields import blank_text_as_none, collapse_whitespace

print(blank_text_as_none("   "))  # None
print(collapse_whitespace("  Rua   das\tFlores "))  # Rua das Flores
```

!!! tip "Dinheiro com `Decimal`"
    Use as variantes `Decimal*` onde a fração multiplica dinheiro:
    `Decimal * float` levanta `TypeError`, e converter um dos lados é o que
    move o centavo.

## Recapitulando

- O tipo carrega a regra; o schema fica legível.
- `image_media_type_field(...)` restringe um `ImageMediaTypeEnum` e lista só
  os tipos aceitos no JSON Schema.
- `OptionalTextField` e `CollapsedStrField` dão uma forma só ao texto digitado.
- Veja também [Tipos de mídia](media.md) e [Brasil](br.md) (`CPFField`...).
