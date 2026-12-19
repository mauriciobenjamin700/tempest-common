---
description: "Como usar o BaseSchema do tempest-common (configuração compartilhada, to_dict, to_json, enums) e os envelopes de resposta, erro e paginação."
---

# Schemas

Todo DTO de um pacote Tempest herda de `BaseSchema`. Ele junta numa classe
a configuração que todo schema repetia à mão.

## Primeiro schema

```python
from tempest_common.schemas import BaseSchema


class UserSchema(BaseSchema):
    name: str
    email: str
    nickname: str | None = None


user: UserSchema = UserSchema(name="  Ana  ", email="ana@example.com", role="admin")
print(user.name)  # Ana
print(user.to_dict())  # {'name': 'Ana', 'email': 'ana@example.com'}
print(user.to_dict(exclude=["email"], include={"id": 1}))  # {'name': 'Ana', 'id': 1}
print(user.to_json())  # {"name":"Ana","email":"ana@example.com","nickname":null}
```

O que aconteceu, linha a linha:

1. `"  Ana  "` virou `"Ana"`: `str_strip_whitespace=True` apara toda string.
2. `role="admin"` sumiu sem erro: `extra="ignore"` descarta campo desconhecido.
3. `to_dict()` deixou `nickname` de fora: ele tira `None` e o que não foi
   passado (`exclude_none` + `exclude_unset`).
4. `exclude` e `include` filtram e acrescentam chaves numa passada só.

## A configuração

| Opção | Valor | Efeito |
| --- | --- | --- |
| `extra` | `"ignore"` | campo desconhecido é descartado |
| `from_attributes` | `True` | aceita objeto de ORM (`model_validate(row)`) |
| `use_enum_values` | `True` | o campo guarda o **valor** do enum |
| `str_strip_whitespace` | `True` | apara toda `str` |
| `validate_assignment` | `True` | revalida na atribuição |
| `arbitrary_types_allowed` | `True` | aceita tipo que o Pydantic não conhece |

!!! warning "Enum em campo de schema"
    Com `use_enum_values=True` o campo guarda o valor, não o membro. Compare
    com `==`/`in` e use enum baseado em `str` (`BaseStrEnum`, `StrEnum`) —
    com `Enum` comum a igualdade com o membro dá `False`. Veja [Enums](enums.md).

## Envelopes de resposta

Além do `BaseSchema`, o subpacote traz os envelopes que toda API Tempest
devolve:

- `BaseResponseSchema` (`id`, `is_active`, `created_at`, `updated_at`), com
  `id` `UUID` por padrão e `BaseResponseSchema[int]` para chave inteira. As
  peças avulsas são `PrimaryKeySchemaMixin`, `ActiveFlagSchemaMixin` e
  `TimestampSchemaMixin`; os timestamps saem sempre em UTC.
- `ErrorResponseSchema` (`detail`, `code`, `details`, `field`), o corpo de
  erro. O cliente decide por `code`, nunca por `detail`, que muda com o
  idioma.
- `build_pagination_link_header`, o cabeçalho `Link` (RFC 8288) de uma
  listagem paginada.

```python
from datetime import datetime, timedelta, timezone
from uuid import UUID

from tempest_common.schemas import (
    BaseResponseSchema,
    ErrorResponseSchema,
    build_pagination_link_header,
)


class ProductResponseSchema(BaseResponseSchema[int]):
    name: str


product: ProductResponseSchema = ProductResponseSchema(
    id=7,
    is_active=True,
    created_at=datetime(2026, 1, 1, 9, 0, tzinfo=timezone(timedelta(hours=-3))),
    updated_at=datetime(2026, 1, 1, 12, 0),
    name="Café",
)
print(product.created_at.isoformat())  # 2026-01-01T12:00:00+00:00
print(product.updated_at.tzinfo)  # UTC


class TagResponseSchema(BaseResponseSchema):
    label: str


tag: TagResponseSchema = TagResponseSchema.model_validate(
    {
        "id": "123e4567-e89b-12d3-a456-426614174000",
        "is_active": True,
        "created_at": "2026-01-01T12:00:00Z",
        "updated_at": "2026-01-01T12:00:00Z",
        "label": "promo",
    }
)
print(isinstance(tag.id, UUID))  # True

error: ErrorResponseSchema = ErrorResponseSchema(
    detail="Produto não encontrado",
    code="PRODUCT_NOT_FOUND",
    details={"product_id": 7},
)
print(error.to_json())  # {"detail":"Produto não encontrado","code":"PRODUCT_NOT_FOUND","details":{"product_id":7},"field":null}

link: str = build_pagination_link_header(
    "/api/products?q=caf%C3%A9",
    page=2,
    page_size=20,
    pages=3,
)
print(link.split(", ")[2])  # </api/products?q=caf%C3%A9&page=3&page_size=20>; rel="next"
```

1. `created_at` às 9h em `-03:00` virou 12h em UTC; `updated_at` sem fuso
   foi lido como UTC.
2. Sem parâmetro, `id` é `UUID`.
3. O `Link` preserva a query existente (`q=caf%C3%A9` não é codificado de
   novo) e omite `prev`/`next` quando não existem.

## Recapitulando

- Herde de `BaseSchema` em vez de repetir `model_config`.
- `to_dict(exclude=..., include=...)` e `to_json()` serializam.
- `BaseResponseSchema`, `ErrorResponseSchema` e `build_pagination_link_header`
  são os envelopes de resposta, sem framework.
