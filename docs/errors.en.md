---
description: "ValidationValueError: the ValueError with a stable code that the BR validators raise, so messages are translated by code, not by phrase."
---

# Errors

Pydantic files everything a field validator raises under a single type,
`value_error`, with the original exception in `ctx["error"]`. For whoever
translates messages by type, `invalid CPF/CNPJ`, `invalid CEP` and the
`ValueError` of your own validator become the same thing, and the only way to
tell them apart would be comparing the English phrase. That coupling breaks
silently the day the phrase changes.

`ValidationValueError` fixes that: it is a `ValueError` with a stable `code`
(`INVALID_CPF`, `INVALID_UF`, `UNKNOWN_CITY`...) and `params` to interpolate
into the message. Every validator of [`tempest_common.br`](br.md) raises it.

## Complete example: translate by code

```python
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ValidationError

from tempest_common.br import CPFField
from tempest_common.errors import ValidationValueError

CATALOG: dict[str, str] = {
    "INVALID_CPF": "CPF inválido",
    "TOO_YOUNG": "Idade mínima: {minimum} anos",
}


def at_least_18(age: int) -> int:
    if age < 18:
        raise ValidationValueError("TOO_YOUNG", "too young", params={"minimum": 18})
    return age


class SignupSchema(BaseModel):
    cpf: CPFField
    age: Annotated[int, AfterValidator(at_least_18)]


def messages(exc: ValidationError) -> list[str]:
    found: list[str] = []
    for error in exc.errors():
        inner = error.get("ctx", {}).get("error")
        if isinstance(inner, ValidationValueError) and inner.code in CATALOG:
            found.append(CATALOG[inner.code].format(**inner.params))
        else:
            found.append(error["msg"])
    return found


try:
    SignupSchema.model_validate({"cpf": "123", "age": 16})
except ValidationError as exc:
    print(messages(exc))  # ['CPF inválido', 'Idade mínima: 18 anos']
    print(exc.errors()[1]["msg"])  # Value error, too young
```

What happened:

1. `CPFField` raised `ValidationValueError("INVALID_CPF", ...)`.
2. The custom validator `at_least_18` raised the same class, with `params`.
3. `messages` read `ctx["error"]`, found the `code` in the catalog and
   formatted it with the `params`. An error without a known code falls back
   to Pydantic's `msg`.
4. `str(exc)` is still the English phrase, so Pydantic's `msg` does not change
   for whoever does not read the code.

!!! tip "In a Django project"
    `messages` is the shape of a validation handler: swap `CATALOG` for your
    project's `gettext` and call it where the Pydantic `ValidationError` is
    handled. `tempest-fastapi-sdk` already does this in its own handler,
    resolving `VALIDATION.<code>` in its message catalog.

## Attributes

| Attribute | Type | What it is |
| --- | --- | --- |
| `code` | `str` | catalog key, `UPPER_SNAKE`, which keeps it apart from Pydantic's error types (`lower_snake`) |
| `params` | `dict[str, Any]` | values for the translated message; always a `dict`, empty by default |

## Recap

- Raise `ValidationValueError(code, phrase, params=...)` in your validator.
- Read `code` and `params` from `ctx["error"]` to translate.
- It is still a `ValueError`: every existing `except ValueError` catches it.
