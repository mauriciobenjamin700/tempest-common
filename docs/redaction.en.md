---
description: "RedactionPolicy, RedactionFilter, init_sentry, redact_request_url, describe_exception and safe_exc_info: hide passwords, tokens, e-mails and the refused value before they reach the log or Sentry."
---

# Credential redaction

A log that writes `Authorization: Bearer eyJ...` hands the token to whoever
reads the log. `tempest_common.redaction` hides credentials **before** the
record leaves the process: in the log, in Sentry, or in any text you pass.

## The policy

`RedactionPolicy` describes what to hide, in two ways:

- **by key name**: `password`, `token`, `authorization`, `api_key`...
  (`DEFAULT_REDACT_KEYS`), plus whatever you add in `extra_keys`;
- **by value shape**: e-mail, `Bearer ...`, JWT and the token of capability
  URLs (`DEFAULT_REDACT_PATTERNS`), plus `extra_patterns`.

```python
from tempest_common.redaction import RedactionPolicy

policy = RedactionPolicy(extra_keys=("cpf",))

print(policy.redact_text("contact: ana@example.com"))  # contact: [REDACTED]
print(policy.redact_value({"user": "ana", "password": "x", "cpf": "123"}))  # {'user': 'ana', 'password': '[REDACTED]', 'cpf': '[REDACTED]'}
print(policy.is_sensitive_key("X-Api-Key"))  # True
```

CPF, CNPJ and phone numbers need check digits, which a text pattern cannot
verify: for those use
[`BrazilianRedactionPolicy`](br.md#hide-documents-and-phones-in-free-text).

To show a recognizable piece of a value instead of erasing it, use a
[display mask](masking.md).

`redact_value` returns a copy and walks dicts, lists and tuples;
`redact_in_place` rewrites the object itself.

## In the log: `RedactionFilter`

`RedactionFilter` applies the policy to the `LogRecord` before any
formatter: message, arguments, `extra` fields, traceback and `stack_info`.

```python
import io
import logging

from tempest_common.redaction import RedactionFilter, RedactionPolicy

stream = io.StringIO()
handler = logging.StreamHandler(stream)
handler.addFilter(RedactionFilter(RedactionPolicy()))

logger = logging.getLogger("docs.redaction")
logger.propagate = False
logger.addHandler(handler)
logger.warning("login failed for %s", "ana@example.com")

print(stream.getvalue().strip())  # login failed for [REDACTED]
```

!!! warning "On the handler, not the logger"
    A logger's filters do not run for records propagated from a child
    logger; a handler's do. That is why the filter goes on the handler, and
    [`configure_logging(redact=True)`](logging.md) hangs it on every handler
    it installs.

## In Sentry: `make_sentry_before_send`

Sentry's `EventScrubber` hides a value by the **name of its key**. A token
with no key of its own, such as the header inside a frame variable's
`scope`, passes through. `make_sentry_before_send` runs the policy over every
string of the event, at any depth, and writes `[Filtered]` like Sentry does.

```python
from tempest_common.redaction import make_sentry_before_send

before_send = make_sentry_before_send()
event: dict[str, object] = {"extra": {"header": "Bearer abc.def.ghi"}}

print(before_send(event, {}))  # {'extra': {'header': '[Filtered]'}}
```

In a real project: `sentry_sdk.init(dsn=..., before_send=make_sentry_before_send())`.
Nothing here imports `sentry_sdk`; the callback only needs the event's shape.

!!! info "Header pairs of the ASGI `scope`"
    In frame vars, the `scope` carries headers as pairs
    `["b'cookie'", "b'...'"]`: the name is the sibling item, not a dict key,
    and a `Cookie` or `X-Token` value has no shape a text pattern
    recognises. So `redact_in_place` (and `redact_value`) reads every
    two-item list or tuple whose first item is a sensitive name as a
    `(name, value)` pair and replaces the whole value, keeping its type
    (`b'[Filtered]'`, `bytes`, `str`). The default Sentry policy adds the
    `session` fragment to the keys, so `tempest_session=...` quoted in text
    is hidden too.

The value a validation refused is hidden too. The callback reads the exception
off Sentry's `hint` and writes the summary of
[`describe_exception`](#an-exception-without-the-refused-value) in place of its text,
in the whole chain and in the frames' variables. In a log with no exception
(`logger.error(f"refused: {error}")`) it hides the `input_value`.

!!! warning "A local variable with a harmless name still goes"
    Sentry sends each frame's variables. A value in `nickname` or in
    `payload["notes"]` has no sensitive name and no known shape, and goes
    through. If your service handles data like that, pass
    `include_local_variables=False` to `sentry_sdk.init`.

## Capability URLs

`redact_capability_url` hides the token of a route like `/activate/{token}`
and the value of `signature=` / `*token=` in the query string.

```python
from tempest_common.redaction import redact_capability_url

print(redact_capability_url("/auth/activate/abc123?next=/home"))  # /auth/activate/[REDACTED]?next=/home
print(redact_capability_url("/files/a.pdf?signature=f00&expires=1"))  # /files/a.pdf?signature=[REDACTED]&expires=1
```

### The whole URL of a request: `redact_request_url`

Other credentials travel in the query: `code` and `state` in the OAuth
callback, `ticket` in a stream, `token` in a WebSocket. `redact_request_url`
hides those four **and** does what `redact_capability_url` does. Run it on
every path or query before writing it to a log, a trace or an error report:

```python
from tempest_common.redaction import redact_request_url, register_credential_query_keys

print(redact_request_url("/auth/callback?code=4/0Ab&state=xyz"))  # /auth/callback?code=[REDACTED]&state=[REDACTED]
print(redact_request_url("ticket=eyJ&page=2"))  # ticket=[REDACTED]&page=2
print(redact_request_url("country_code=BR"))  # country_code=BR

print(redact_request_url("invite_key=abc"))  # invite_key=abc
register_credential_query_keys("invite_key")
print(redact_request_url("invite_key=abc"))  # invite_key=[REDACTED]
```

The name is matched whole, which is why `country_code` stays. A parameter of
yours that carries a credential is added once, with
`register_credential_query_keys`, and holds for the whole process.

## Turning Sentry on: `init_sentry`

`init_sentry` calls `sentry_sdk.init` the same way in the API and in every
worker, with the redaction above already installed. `sentry-sdk` comes in the
`[sentry]` extra, and is imported only when there is a DSN.

```python
from dataclasses import dataclass

from tempest_common.redaction import init_sentry


@dataclass(frozen=True)
class Settings:
    SENTRY_DSN: str = ""
    SENTRY_ENVIRONMENT: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float | None = None
    SENTRY_PROFILES_SAMPLE_RATE: float | None = None

    @property
    def sentry_configured(self) -> bool:
        return bool(self.SENTRY_DSN)


print(init_sentry(Settings(), component="worker"))  # False
```

Without a DSN it does nothing and returns `False`. With one, it returns `True`
and:

- installs `before_send` and the trace and log hooks, so the URL of a span
  leaves without the credential too;
- turns an `ERROR` log record into an event. `sentry-sdk` 3.x does not do that
  by itself, and it is how a worker's failure shows up;
- tags every event with `component` (`api` or `worker`);
- in a process that already has an active client, changes nothing and returns
  `False`.

The settings only need the five names of the example (`SentrySettingsLike`);
`tempest-fastapi-sdk`'s `SentrySettings` has that shape. Anything else you pass
(`release=`, `traces_sampler=`...) goes to `sentry_sdk.init`.

!!! note "`component=\"api\"` needs FastAPI"
    It turns on the Starlette and FastAPI integrations. Without both installed,
    `sentry-sdk` raises `DidNotEnable`.

## An exception without the refused value

The text of a `ValidationError` prints `input_value=...`. In an invalid
sign-up that is the password in plain text, and it reaches the log **twice**:
in the message and on the last line of the traceback.

`describe_exception` gives the text for the message, and `safe_exc_info` the
exception for `exc_info=`:

```python
import traceback

from pydantic import Field, ValidationError

from tempest_common.redaction import describe_exception, safe_exc_info
from tempest_common.schemas import BaseSchema


class SignupSchema(BaseSchema):
    email: str
    password: str = Field(min_length=8)


payload: dict[str, str] = {"email": "ana@example.com", "password": "hunter2"}
try:
    SignupSchema.model_validate(payload)
except ValidationError as error:
    print("hunter2" in str(error))  # True
    print(describe_exception(error))  # pydantic_core._pydantic_core.ValidationError: SignupSchema: 1 validation error; password: String should have at least 8 characters [string_too_short]
    safe: str = "".join(traceback.format_exception(safe_exc_info(error)))
    print("hunter2" in safe)  # False
    print("model_validate" in safe)  # True
```

- The summary has the model, the field, the message and the error type.
  `input` and `ctx` are left out.
- `safe_exc_info` keeps **the frames** and replaces only the text. It also
  holds when the `ValidationError` is in `__cause__`, in `__context__` or in an
  `ExceptionGroup`, and when the outer exception copied its text
  (`f"failed: {exc}"`).
- An exception that carries no data comes back **itself**, with its full
  message and traceback.

In [`LogUtils`](logging.md), the two go in like this:

```python
import json
import tempfile
from pathlib import Path

from pydantic import Field, ValidationError

from tempest_common.logging import LogUtils
from tempest_common.redaction import describe_exception, safe_exc_info
from tempest_common.schemas import BaseSchema


class SignupSchema(BaseSchema):
    password: str = Field(min_length=8)


payload: dict[str, str] = {"password": "hunter2"}
with tempfile.TemporaryDirectory() as tmp:
    log = LogUtils("signup", log_dir=tmp, stdout=False, scope="logger")
    try:
        SignupSchema.model_validate(payload)
    except ValidationError as error:
        log.error(
            "sign-up refused: %s",
            describe_exception(error),
            exc_info=safe_exc_info(error),
        )

    line = json.loads((Path(tmp) / "error.log").read_text().splitlines()[0])
    print("hunter2" in line["message"] + line["exception"])  # False

    for handler in list(log.logger.handlers):
        log.logger.removeHandler(handler)
        handler.close()
```

!!! note "Your validator's message"
    `raise ValueError(f"{value} is weak")` returns the password inside the
    message. When a validator's message repeats a value of the input, it is
    written as `message withheld: it repeats the input`. A value with
    fewer than four letters or digits only counts when it stands alone: `1`
    is not found inside `10`. A field name (`start`) does not count as a
    value. A message that shows **a piece** of the value is not recognised:
    do not put the value in the message.

### Declaring other types

Only Pydantic's `ValidationError` is registered. If another library of yours
quotes the data it refused (a database driver, for example), register the type
once, at import:

```python
from tempest_common.redaction import (
    describe_exception,
    register_exception_describer,
    safe_exc_info,
)


class DriverError(Exception):
    """Quotes the row it refused."""


def describe_driver_error(error: DriverError) -> str:
    return "unique violation; row withheld"


print(describe_exception(DriverError("Key (cpf)=(123) already exists")))  # DriverError: Key (cpf)=(123) already exists

register_exception_describer(DriverError, describe_driver_error)
error: DriverError = DriverError("Key (cpf)=(123) already exists")
print(describe_exception(error))  # DriverError: unique violation; row withheld
print(safe_exc_info(error))  # DriverError: unique violation; row withheld
```

The registration applies to the whole process and to subclasses. In the chain,
what is **below** a registered type is dropped, because it repeats the same
data.

## A credential in the URL of a log line

The log of an HTTP client usually quotes the whole URL. The default policy hides
the value of `?ticket=` (which opens an SSE stream) and of `?key=` (an API key
in the query):

```python
from tempest_common.redaction import RedactionPolicy

policy: RedactionPolicy = RedactionPolicy()
print(policy.redact_text("GET /geocode?key=abc&q=rua"))  # GET /geocode?key=[REDACTED]&q=rua
print(policy.redact_text("cache miss, key=user:42"))  # cache miss, key=user:42
```

It applies only to a URL parameter, after `?` or `&`: a loose `key=` in the
text, `ticket_id=` and `monkey=` stay as they are. A name you give to
`register_credential_query_keys` is included. `code` and `state` are left out,
because a log also quotes URLs whose `code` is an error; to hide them, use
`extra_patterns=[CREDENTIAL_QUERY_PATTERN]`.

## Recap

- `RedactionPolicy`: sensitive key by name, sensitive value by shape.
- `RedactionFilter` goes on the **handler**.
- `make_sentry_before_send()` covers what `EventScrubber` cannot see.
- `redact_request_url` on the path and query of a request;
  `register_credential_query_keys` for a parameter of yours.
- `init_sentry` turns Sentry on in the API and the workers, with the redaction
  installed.
- `describe_exception` and `safe_exc_info`: the exception in the log without
  the refused value; `register_exception_describer` teaches other types.
- `tempest-fastapi-sdk` re-exports these same objects from
  `tempest_fastapi_sdk.core`.
