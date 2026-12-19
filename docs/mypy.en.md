---
description: "mypy plugin that reads an enum field of a use_enum_values model as its value, catching the .value that fails at runtime."
---

# mypy plugin

[`BaseSchema`](schemas.md) turns on `use_enum_values=True`: a field annotated
with an enum stores the **value** (`"paid"`), not the member
(`StatusEnum.PAID`). The annotation still says the enum, so mypy accepts code
the runtime refuses.

## The problem

```text
from tempest_common.enums import BaseStrEnum
from tempest_common.schemas import BaseSchema


class StatusEnum(BaseStrEnum):
    PAID = "paid"


class OrderSchema(BaseSchema):
    status: StatusEnum


def describe(status: StatusEnum) -> str:
    return status.name


order = OrderSchema(status=StatusEnum.PAID)
print(order.status.value)
print(describe(order.status))
```

With only Pydantic's plugin, `mypy --strict` answers
`Success: no issues found in 1 source file`. At runtime the first line fails:

```text
AttributeError: 'str' object has no attribute 'value'
```

## Turn the plugin on

In `pyproject.toml`, next to Pydantic's plugin:

```toml
[tool.mypy]
plugins = ["pydantic.mypy", "tempest_common.mypy"]
```

The order does not matter: each one answers hooks the other does not claim.
With the plugin, the same file gives:

```text
probe.py:18: error: "str" has no attribute "value"  [attr-defined]
probe.py:19: error: Argument 1 to "describe" has incompatible type "str"; expected "StatusEnum"  [arg-type]
```

## What it changes

Reading the field yields the type of the value: `str` for a `str` enum
(`BaseStrEnum`, `StrEnum`), `int` for an `int` enum (`BaseIntEnum`) and
`object` for a plain `Enum`. `Optional`, unions, `list`, `tuple` and `dict`
are rewritten argument by argument.

```python
from tempest_common.enums import BaseStrEnum
from tempest_common.schemas import BaseSchema


class StatusEnum(BaseStrEnum):
    PAID = "paid"


class OrderSchema(BaseSchema):
    status: StatusEnum
    history: list[StatusEnum] = []


def label(status: str) -> str:
    return status.upper()


order = OrderSchema(status=StatusEnum.PAID, history=[StatusEnum.PAID])
copy = OrderSchema(status=order.status)
print(label(order.status))  # PAID
print(order.history)  # ['paid']
print(copy.status == StatusEnum.PAID)  # True
```

The constructor still takes the member and now takes the value as well:
`OrderSchema(status=order.status)` receives a `str`, which Pydantic validates
back into the enum.

!!! warning "Only mypy runs plugins"
    Pyright, Pylance and basedpyright keep reading the annotation as written.
    A constructor called through a subscripted generic (`Model[T](...)`) is
    not widened either: convert there with `StatusEnum(value)`.

!!! info "If you use `tempest-fastapi-sdk`"
    The SDK also exposes this plugin as `tempest_fastapi_sdk.mypy`. One of
    the two names in the list is enough.

## Recap

- `use_enum_values=True` stores the value; without the plugin, mypy trusts
  the annotation.
- `plugins = ["pydantic.mypy", "tempest_common.mypy"]`, in either order.
- `tempest_common.mypy` imports `mypy`: it is for mypy to load, not for your
  code to import.
