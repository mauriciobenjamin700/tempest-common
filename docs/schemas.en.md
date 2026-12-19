---
description: "How to use tempest-common's BaseSchema: shared configuration, to_dict, to_json and the enum caveat."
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

## Recap

- Inherit from `BaseSchema` instead of repeating `model_config`.
- `to_dict(exclude=..., include=...)` and `to_json()` serialize.
