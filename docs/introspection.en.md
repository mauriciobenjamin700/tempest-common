---
description: "accepts_keyword: tell whether a callable takes a keyword argument before passing it, so an old override does not break."
---

# Introspection

A library that calls a method its consumer may override cannot just start
passing a new argument: the old override, written before the argument
existed, raises `TypeError` at runtime. The type checker does not see it,
because the override lives in the consumer's code.

`accepts_keyword` reads the signature and answers whether the argument can
be passed by name.

## Complete example

```python
from tempest_common.introspection import accepts_keyword


class Notifier:
    def send(self, message: str, *, locale: str = "pt-BR") -> str:
        return f"[{locale}] {message}"


class LegacyNotifier(Notifier):
    def send(self, message: str) -> str:  # type: ignore[override]
        return message


def deliver(notifier: Notifier, message: str) -> str:
    if accepts_keyword(notifier.send, "locale"):
        return notifier.send(message, locale="en-US")
    return notifier.send(message)


print(deliver(Notifier(), "hi"))  # [en-US] hi
print(deliver(LegacyNotifier(), "oi"))  # oi
```

`LegacyNotifier` was written when `send` had no `locale` yet (the
`# type: ignore[override]` is there only because the example puts both
versions in one file). Without `accepts_keyword`, `deliver` would raise
`TypeError` on it.

## What counts as accepted

| Parameter | `accepts_keyword` |
| --- | --- |
| `def f(locale)` or `def f(*, locale)` | `True` |
| `def f(**kwargs)` | `True` |
| `def f(locale, /)` (positional-only) | `False` |
| a signature `inspect` cannot read | `False` |

## Recap

- Read the signature once and pass the new argument only when it is
  accepted.
- Standard library only, no dependency.
