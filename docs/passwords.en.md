---
description: "Passwords: PasswordUtils (bcrypt, [password] extra), PasswordPolicy, check_password_policy and generate_password, born inside the policy."
---

# Passwords

Four pieces, in `tempest_common.security`:

- `PasswordUtils` hashes and verifies passwords with bcrypt, off the event
  loop too (`hash_async`, `verify_async`).
- `PasswordPolicy` holds the three rules (minimum length, maximum bytes,
  complexity) and `check_password_policy` returns the violation instead of
  raising, so a form can show the message next to the field.
- `generate_password` mints a random password that already satisfies the
  policy.

## Installation

The policy and the generator are standard library only. Hashing needs the
`[password]` extra (`bcrypt`):

```bash
uv add "tempest-common[password]"
```

Without the extra, `import tempest_common.security` works; `PasswordUtils()`
raises `ImportError` naming `tempest-common[password]` and
`tempest-fastapi-sdk[auth]`.

## Complete example

```python
from tempest_common.errors import InvalidInputError
from tempest_common.security import (
    PasswordPolicy,
    PasswordPolicyViolation,
    PasswordTooLongError,
    PasswordUtils,
    check_password_policy,
    generate_password,
)

policy: PasswordPolicy = PasswordPolicy(min_length=10, require_complexity=True)

violation: PasswordPolicyViolation | None = check_password_policy("curta", policy)
assert violation is not None
print(violation.code)  # PASSWORD_TOO_SHORT
print(violation.details)  # {'min_length': 10}
print(check_password_policy("Senha-forte-123", policy))  # None

generated: str = generate_password(min_length=10, require_complexity=True)
print(len(generated))  # 24
print(check_password_policy(generated, policy))  # None

readable: str = generate_password(min_length=12, exclude_ambiguous=True)
print(any(ch in readable for ch in "Il1O0"))  # False

passwords: PasswordUtils = PasswordUtils(rounds=4)
stored: str = passwords.hash("Senha-forte-123")
print(stored[:7])  # $2b$04$
print(passwords.verify("Senha-forte-123", stored))  # True
print(passwords.verify("outra", stored))  # False
print(passwords.dummy_verify("qualquer"))  # False

try:
    passwords.hash("é" * 37)
except PasswordTooLongError as exc:
    print(exc.code)  # VALIDATION_ERROR
    print(exc.details)  # {'max_bytes': 72, 'length_bytes': 74}
    print(isinstance(exc, InvalidInputError), isinstance(exc, ValueError))  # True True
```

## The 72-byte limit

bcrypt refuses input above **72 UTF-8 bytes** — bytes, not characters: an
accented letter costs two, an emoji four. `hash` checks the length before
bcrypt does and raises `PasswordTooLongError`, an `InvalidInputError`
(`422`) that is also a `ValueError`, with `max_bytes` and `length_bytes` in
`details`. Its `code` is the generic `VALIDATION_ERROR`; what tells the
refusal apart is the `PASSWORD_TOO_LONG` key of
`PasswordViolationCodeEnum`.

By default `verify` cuts the password at 72 bytes before checking
(`truncate_legacy_bcrypt=True`): old hashes from `passlib` or
`bcrypt < 5`, which truncated silently, keep matching. `hash` never cuts.

## A missing account costs the same

On the login branch of an account that does not exist, call
`dummy_verify(password)`: it spends one bcrypt check against a throwaway
hash and returns `False`. Without it the refusal returns before any
hashing, and the response time tells which e-mails are registered.

## The error comes from `make_error`

`hash` raises through `tempest_common.errors.make_error(PasswordTooLongError, ...)`.
In a project without a framework, `PasswordTooLongError` itself arrives. A
web layer that registers its own subclass with `register_error_class` gets
that one, and `except PasswordTooLongError` keeps catching it. See
[Errors](errors.md).

## Recap

- `check_password_policy` returns the violation; `generate_password` is
  born inside the policy.
- `PasswordUtils` in the `[password]` extra; use the `*_async` variants in
  `async` code.
- Above 72 bytes, `PasswordTooLongError` (`422`, `ValueError`).
