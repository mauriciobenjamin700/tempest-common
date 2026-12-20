---
description: "How to install tempest-common with uv or pip, what the base brings and what the [image], [totp], [password], [jwt] and [redis] extras add."
---

# Installation

Python **3.12 or newer**.

=== "uv"

    ```bash
    uv add tempest-common
    ```

=== "pip"

    ```bash
    pip install tempest-common
    ```

The base brings only two dependencies, with no upper bound (a cap here
would cap the lock of every project that installs the package):

| Dependency | Floor |
| --- | --- |
| `pydantic` | `>=2.13.5` |
| `httpx` | `>=0.28.1` |

## The `[image]` extra

`tempest_common.images.decode_image` uses Pillow. It stays out of the base:

```bash
uv add "tempest-common[image]"
```

Without the extra, `import tempest_common.images` works; Pillow is only
imported on the first `decode_image` call.

## The `[totp]` extra

`tempest_common.security.TOTPHelper` uses `pyotp`, and the provisioning QR
code uses `segno`. Both stay out of the base:

```bash
uv add "tempest-common[totp]"
```

Without the extra, `import tempest_common.security` works; each one is only
imported on the first call that needs it.

## The `[password]` and `[jwt]` extras

`tempest_common.security.PasswordUtils` uses `bcrypt` (the `[password]`
extra) and `tempest_common.security.JWTUtils` uses PyJWT (the `[jwt]`
extra), with the floors of `tempest-fastapi-sdk`'s `[auth]` extra:

```bash
uv add "tempest-common[password,jwt]"
```

Without them, `import tempest_common.security` works; instantiating the
class raises `ImportError` naming the extra.

## The `[redis]` extra

`tempest_common.cache.AsyncRedisManager` uses `redis` (`redis.asyncio`),
with the floor of `tempest-fastapi-sdk`'s `[cache]` extra:

```bash
uv add "tempest-common[redis]"
```

Without the extra, `import tempest_common.cache` works; `connect()` raises
`ImportError` naming both `tempest-common[redis]` and
`tempest-fastapi-sdk[cache]`.

## Checking

```python
import tempest_common
from tempest_common.text import FuzzyIndex

print(tempest_common.__version__)
index: FuzzyIndex[int] = FuzzyIndex([("São Paulo", 1)])
print(index.search("sao paolo")[0].value)  # 1
```

## Recap

- `uv add tempest-common` installs the base (`pydantic` + `httpx`).
- `[image]` adds Pillow for `decode_image`.
- `[totp]` adds `pyotp` and `segno` for TOTP.
- `[password]` adds `bcrypt`, and `[jwt]` PyJWT.
- `[redis]` adds `redis` for `tempest_common.cache`.
