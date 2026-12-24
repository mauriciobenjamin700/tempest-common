---
description: "RedactionPolicy, RedactionFilter and make_sentry_before_send: hide passwords, tokens, e-mails and capability URLs before they reach the log or Sentry."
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

## Capability URLs

`redact_capability_url` hides the token of a route like `/activate/{token}`
and the value of `signature=` / `*token=` in the query string.

```python
from tempest_common.redaction import redact_capability_url

print(redact_capability_url("/auth/activate/abc123?next=/home"))  # /auth/activate/[REDACTED]?next=/home
print(redact_capability_url("/files/a.pdf?signature=f00&expires=1"))  # /files/a.pdf?signature=[REDACTED]&expires=1
```

## Recap

- `RedactionPolicy`: sensitive key by name, sensitive value by shape.
- `RedactionFilter` goes on the **handler**.
- `make_sentry_before_send()` covers what `EventScrubber` cannot see.
- `tempest-fastapi-sdk` re-exports these same objects from
  `tempest_fastapi_sdk.core`.
