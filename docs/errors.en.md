---
description: "TempestError and the framework-free 4xx categories, make_error with per-category and per-class registration, and the ValidationValueError with a stable code."
---

# Errors

Code that must not import a framework (this package, `tempest-agents`, a
module of yours that runs under FastAPI and under Django) still has to refuse
input, say something does not exist or that the caller may not do it.
Raising `fastapi.HTTPException` ties that code to FastAPI. Raising
`ValueError` loses the status and the `code`.

`tempest_common.errors` covers both ends:

- a **framework-free** error family, with `message`, `code` and `details`;
- a process-wide **translation point**: the web layer registers its class
  once and from then on gets its own exception, with the same `4xx`.

## The categories

| Class | `ErrorKindEnum` | `status_code` | default `code` |
| --- | --- | --- | --- |
| `InvalidInputError` | `INVALID_INPUT` | 422 | `VALIDATION_ERROR` |
| `UnauthorizedError` | `UNAUTHORIZED` | 401 | `UNAUTHORIZED` |
| `ForbiddenError` | `FORBIDDEN` | 403 | `FORBIDDEN` |
| `NotFoundError` | `NOT_FOUND` | 404 | `NOT_FOUND` |
| `ConflictError` | `CONFLICT` | 409 | `CONFLICT` |
| `PayloadTooLargeError` | `PAYLOAD_TOO_LARGE` | 413 | `FILE_TOO_LARGE` |
| `TooManyRequestsError` | `TOO_MANY_REQUESTS` | 429 | `TOO_MANY_REQUESTS` |

All of them inherit from `TempestError`, which inherits from `Exception` and
nothing else. The `code` values are those of the `tempest-fastapi-sdk`
exceptions (`ValidationException`, `NotFoundException`...), and the
[messages](i18n.md) catalog translates each one.

## Complete example: raise and catch without a framework

```python
from tempest_common.errors import (
    InvalidInputError,
    TempestError,
    make_error,
)


class PasswordTooLongError(InvalidInputError):
    code: str = "PASSWORD_TOO_LONG"
    message: str = "Password is too long"


def check_password(password: str) -> None:
    if len(password.encode()) > 72:
        raise make_error(PasswordTooLongError, details={"max_bytes": 72})


def answer(password: str) -> tuple[int, dict[str, object]]:
    try:
        check_password(password)
    except TempestError as exc:
        return exc.status_code, {"code": exc.code, "details": exc.details}
    return 200, {}


print(answer("x" * 100))  # (422, {'code': 'PASSWORD_TOO_LONG', 'details': {'max_bytes': 72}})
print(answer("short"))  # (200, {})
```

What happened:

1. `PasswordTooLongError` is a specific class: it inherits the category
   (`422`) from `InvalidInputError` and declares its own `code`.
2. `make_error(PasswordTooLongError, ...)` built the exception. With nothing
   registered it is `PasswordTooLongError` itself, with the class's default
   `message` and `code`.
3. `answer` is the shape of a Django view: it catches `TempestError` and
   answers with `status_code`, `code` and `details`.

!!! tip "Why `raise make_error(...)` and not `raise PasswordTooLongError(...)`"
    Raising directly works, but only ever raises the class from here.
    `make_error` consults the registry and lets the web layer swap in its
    own class. The caller always raises (`raise make_error(...) from exc`),
    so chaining and the type checker's control flow stay in place.

## Complete example: the web layer registers its class

The web layer declares a class that inherits from **both**: the framework's
exception first, the class from here second. It registers once, at import.
`FakeHTTPException` below stands in for FastAPI's `HTTPException`, so the
example runs without it.

```python
from typing import Any

from tempest_common.errors import (
    ErrorKindEnum,
    InvalidInputError,
    NotFoundError,
    make_error,
    register_error_class,
)


class FakeHTTPException(Exception):
    def __init__(self, status_code: int, detail: str | None = None) -> None:
        self.status_code = status_code
        self.detail = detail


class AppException(FakeHTTPException):
    status_code: int = 500
    message: str = "Internal server error"
    code: str = "INTERNAL_SERVER_ERROR"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code if code is not None else type(self).code
        self.details: dict[str, Any] = details or {}
        self.message = message if message is not None else type(self).message
        super().__init__(type(self).status_code, self.message)


class PasswordTooLongError(InvalidInputError):
    code: str = "PASSWORD_TOO_LONG"


class PasswordTooLongException(AppException, PasswordTooLongError):
    status_code: int = 422
    code: str = "PASSWORD_TOO_LONG"


class NotFoundException(AppException, NotFoundError):
    status_code: int = 404
    code: str = "NOT_FOUND"


register_error_class(PasswordTooLongError, PasswordTooLongException)
register_error_class(NotFoundError, NotFoundException)

try:
    raise make_error(PasswordTooLongError, details={"max_bytes": 72})
except PasswordTooLongError as exc:
    print(type(exc).__name__, isinstance(exc, FakeHTTPException))  # PasswordTooLongException True
    print(exc.status_code, exc.code, exc.details)  # 422 PASSWORD_TOO_LONG {'max_bytes': 72}

error = make_error(ErrorKindEnum.NOT_FOUND, "voice not found")
print(type(error).__name__)  # NotFoundException
```

What happened:

1. `PasswordTooLongException` is both the framework's exception and a
   `PasswordTooLongError`. The MRO linearizes without conflict: the
   framework family first, this one second, `Exception` last.
2. `register_error_class` requires the replacement to be a **subclass** of
   the registered class. That is what keeps the framework-free
   `except PasswordTooLongError` catching it.
3. `make_error` passed the `code` of the class from here. Even a
   replacement that forgets to declare `code` (and would inherit
   `VALIDATION_ERROR` from the framework side) answers `PASSWORD_TOO_LONG`.
4. Registering the class of a **category** (`NotFoundError`) also serves
   `make_error(ErrorKindEnum.NOT_FOUND, ...)`.

!!! warning "A specific class does not fall back to its category"
    With only `InvalidInputError` registered,
    `make_error(PasswordTooLongError)` returns the `PasswordTooLongError`
    from here, not the category's replacement: that replacement is no
    `PasswordTooLongError`, and the framework-free `except` would stop
    catching it. Register each specific class.

## Per-category registration

`register_error_factory(kind, factory)` is the mechanism `tempest-agents`
published first, with the same signature. The factory is any callable
`(message, /, *, code, details) -> BaseException`, and receives `code=None`
when the raise site passed none. `make_error(kind, ...)` looks up: the
kind's factory, then the class registered for the category
(`DEFAULT_ERRORS[kind]`), then the category itself.

!!! info "Process state"
    Both registries are module variables, one per process, and
    `tempest-fastapi-sdk` and `tempest-agents` use these same objects.
    Register at import or startup, never per request. Both registration
    functions return what they replaced, so a test can restore it.

## `ValidationValueError`

Pydantic files everything a field validator raises under a single type,
`value_error`, with the original exception in `ctx["error"]`. For whoever
translates messages by type, `invalid CPF/CNPJ`, `invalid CEP` and the
`ValueError` of your own validator become the same thing, and the only way to
tell them apart would be comparing the English phrase. That coupling breaks
silently the day the phrase changes.

`ValidationValueError` fixes that: it is a `ValueError` with a stable `code`
(`INVALID_CPF`, `INVALID_UF`, `UNKNOWN_CITY`...) and `params` to interpolate
into the message. Every validator of [`tempest_common.br`](br.md) raises it.

### Complete example: translate by code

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

### Attributes

| Attribute | Type | What it is |
| --- | --- | --- |
| `code` | `str` | catalog key, `UPPER_SNAKE`, which keeps it apart from Pydantic's error types (`lower_snake`) |
| `params` | `dict[str, Any]` | values for the translated message; always a `dict`, empty by default |

## Recap

- Raise with `raise make_error(Class, ...)` or `make_error(ErrorKindEnum.X, ...)`.
- Without a framework, catch `TempestError` (or the specific class) and
  answer with `status_code`, `code` and `details`.
- In a web layer, declare `class X(YourException, ClassFromHere)` and
  register it with `register_error_class` once per process.
- Raise `ValidationValueError(code, phrase, params=...)` in your validator.
- Read `code` and `params` from `ctx["error"]` to translate.
- It is still a `ValueError`: every existing `except ValueError` catches it.
