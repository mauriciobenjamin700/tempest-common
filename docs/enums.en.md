---
description: "BaseStrEnum, BaseIntEnum and LocaleEnum: enums whose members are real str or int, with introspection helpers."
---

# Enums

`BaseStrEnum` and `BaseIntEnum` are enums whose members **are** `str` and
`int`. So a member goes straight into a `String`/`Integer` column, a JSON
payload or an f-string without turning into `"Class.MEMBER"`.

## Complete example

```python
from tempest_common.enums import BaseIntEnum, BaseStrEnum, LocaleEnum, normalize_locale_tag


class OrderStatusEnum(BaseStrEnum):
    PENDING = "pending"
    PAID = "paid"


class PriorityEnum(BaseIntEnum):
    LOW = 1
    HIGH = 2


print(isinstance(OrderStatusEnum.PAID, str))  # True
print(f"status={OrderStatusEnum.PAID}")  # status=paid
print(OrderStatusEnum.values())  # ['pending', 'paid']
print(OrderStatusEnum.choices())  # [('pending', 'PENDING'), ('paid', 'PAID')]
print(OrderStatusEnum.from_value("paid") is OrderStatusEnum.PAID)  # True
print(OrderStatusEnum.from_value("refunded", default=None))  # None
print(f"{PriorityEnum.HIGH:03d}")  # 002
print(normalize_locale_tag("pt_br") is LocaleEnum.PT_BR)  # True
print(normalize_locale_tag("en"))  # en-US
```

## The helpers

| Method | Returns |
| --- | --- |
| `values()` | list of values |
| `keys()` | list of names |
| `choices()` | `(value, name)` pairs |
| `to_dict()` | `{name: value}` |
| `has_value(v)` / `has_key(k)` | `bool` |
| `from_value(v)` | the member, or `ValueError` |
| `from_value(v, default=x)` | the member, or `x` |

`from_value` is typed: `OrderStatusEnum.from_value("paid")` is
`OrderStatusEnum` to mypy, and with `default=None` it is
`OrderStatusEnum | None`.

## `LocaleEnum`

A list of common BCP-47 tags (`LocaleEnum.PT_BR == "pt-BR"`).
`normalize_locale_tag` accepts any case, `_` or `-`, and the bare primary
subtag (`"en"` becomes `EN_US`).

!!! note "Names end in `Enum`"
    Tempest convention: `OrderStatusEnum`, not `OrderStatus`.

## Recap

- A `BaseStrEnum` member is a `str`; a `BaseIntEnum` member an `int`.
- `str(member)` and f-strings give the value.
- `from_value` with `default` avoids a `try/except`.
