---
description: "How to use tempest-common's BaseSchema (shared configuration, to_dict, to_json, enums) and the response, error and pagination envelopes."
---

# Schemas

Every DTO of a Tempest package inherits from `BaseSchema`. It gathers in one
class the configuration every schema used to repeat by hand.

## First schema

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

What happened, line by line:

1. `"  Ana  "` became `"Ana"`: `str_strip_whitespace=True` trims every string.
2. `role="admin"` vanished without an error: `extra="ignore"` drops unknown fields.
3. `to_dict()` left `nickname` out: it drops `None` and what was not passed
   (`exclude_none` + `exclude_unset`).
4. `exclude` and `include` filter and add keys in one pass.

## The configuration

| Option | Value | Effect |
| --- | --- | --- |
| `extra` | `"ignore"` | unknown fields are dropped |
| `from_attributes` | `True` | accepts an ORM object (`model_validate(row)`) |
| `use_enum_values` | `True` | the field holds the enum **value** |
| `str_strip_whitespace` | `True` | trims every `str` |
| `validate_assignment` | `True` | revalidates on assignment |
| `arbitrary_types_allowed` | `True` | accepts types Pydantic does not know |

!!! warning "Enums in schema fields"
    With `use_enum_values=True` the field holds the value, not the member.
    Compare with `==`/`in` and use a `str`-based enum (`BaseStrEnum`,
    `StrEnum`) — with a plain `Enum`, equality with the member is `False`.
    See [Enums](enums.md).

## Response envelopes

Besides `BaseSchema`, the subpackage ships the envelopes every Tempest API
returns:

- `BaseResponseSchema` (`id`, `is_active`, `created_at`, `updated_at`), with a
  `UUID` `id` by default and `BaseResponseSchema[int]` for an integer key. The
  separate pieces are `PrimaryKeySchemaMixin`, `ActiveFlagSchemaMixin` and
  `TimestampSchemaMixin`; timestamps always come out in UTC.
- `ErrorResponseSchema` (`detail`, `code`, `details`, `field`), the error
  body. A client branches on `code`, never on `detail`, which changes with
  the locale.
- `build_pagination_link_header`, the `Link` header (RFC 8288) of a paginated
  listing.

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

1. `created_at` at 9:00 in `-03:00` became 12:00 UTC; the naive `updated_at`
   was read as UTC.
2. Unsubscripted, `id` is a `UUID`.
3. The `Link` keeps the existing query (`q=caf%C3%A9` is not encoded twice)
   and drops `prev`/`next` when they do not exist.

## Recap

- Inherit from `BaseSchema` instead of repeating `model_config`.
- `to_dict(exclude=..., include=...)` and `to_json()` serialize.
- `BaseResponseSchema`, `ErrorResponseSchema` and `build_pagination_link_header`
  are the response envelopes, framework-free.
