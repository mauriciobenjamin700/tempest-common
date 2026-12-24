---
description: "strict_types, typed and require_annotations: a function's annotated types checked on every call, at the edges where data comes from outside."
---

# Runtime types

A type annotation is checked by mypy and **gone** when the code runs. In a
queue message, an API response or a command-line argument, nothing stops a
`str` from arriving where you wrote `int`.

Three decorators in `tempest_common.utils` really check. They use Pydantic's
`validate_call`, already a base dependency.

## Full example

```python
from pydantic import ValidationError

from tempest_common.utils import strict_types, typed


@strict_types
def add(a: int, b: int) -> int:
    return a + b


@typed
def add_loose(a: int, b: int) -> int:
    return a + b


print(add(1, 2))  # 3

converted: int = add_loose("1", 2)  # type: ignore[arg-type]
print(converted)  # 3

try:
    add("1", 2)  # type: ignore[arg-type]
except ValidationError as error:
    print(error.errors()[0]["type"])  # int_type
```

- `strict_types` refuses what is **not already** of the annotated type: `"1"`
  does not become `1`.
- The `# type: ignore` is there because mypy already refuses the call. Data
  from outside does not go through mypy, and that is what the decorators are
  for.
- `typed` converts when there is no ambiguity: `"1"` becomes `1` and the sum
  is `3`.
- Both check the arguments **and** the return value.

## Requiring the annotation

`require_annotations` does not check values. It fails **at import** when the
function has a parameter or a return without annotation:

```python
from tempest_common.utils import require_annotations


def total(price, quantity: int) -> int:  # type: ignore[no-untyped-def]
    return int(price) * quantity


try:
    require_annotations(total)
except TypeError as error:
    print(error)  # total: missing type annotation for parameter 'price'
```

`self`, `cls`, `*args` and `**kwargs` are exempt.

!!! tip "Only at the edges"
    Checking costs time on every call. Use it where data comes in (queue,
    external API, command line), not on internal functions. A request body was
    already validated by its schema.

## Recap

- `strict_types`: checks without converting.
- `typed`: checks and converts when it is safe.
- `require_annotations`: requires the function to be annotated.
