---
description: "Framework-free feature flags: memory, environment-variable and Redis backends, layered, behind the FeatureFlags service."
---

# Feature flags

Turn a feature on and off without a deploy. `FeatureFlags` answers
`is_enabled("name")` over a pluggable backend:

- `MemoryFeatureFlagBackend`: in-process, for tests and development.
- `EnvFeatureFlagBackend`: read-only, from environment variables
  (`FEATURE_NEW_CHECKOUT=true` is the `new_checkout` flag).
- `RedisFeatureFlagBackend`: a Redis hash every replica sees at once.
- `CompositeFeatureFlagBackend`: layers backends; the first with a value
  wins, and a write goes to the first one that accepts writes.

## Complete example

```python
import asyncio

from tempest_common.flags import (
    CompositeFeatureFlagBackend,
    EnvFeatureFlagBackend,
    FeatureFlags,
    MemoryFeatureFlagBackend,
)


async def main() -> None:
    env: EnvFeatureFlagBackend = EnvFeatureFlagBackend(
        environ={"FEATURE_NEW_CHECKOUT": "true", "FEATURE_DARK_MODE": "0"}
    )
    overrides: MemoryFeatureFlagBackend = MemoryFeatureFlagBackend()
    flags: FeatureFlags = FeatureFlags(CompositeFeatureFlagBackend([overrides, env]))

    print(await flags.is_enabled("new_checkout"))  # True
    print(await flags.is_enabled("dark_mode"))  # False
    print(await flags.is_enabled("unknown"))  # False
    print(await flags.is_enabled("unknown", default=True))  # True

    await flags.disable("new_checkout")
    print(await flags.is_enabled("new_checkout"))  # False
    print(await env.get("new_checkout"))  # True
    print(await flags.all())  # {'new_checkout': False, 'dark_mode': False}


asyncio.run(main())
```

## Redis

`RedisFeatureFlagBackend` receives a ready client (`redis.asyncio.Redis`,
with or without `decode_responses`) and only calls
`hget`/`hset`/`hgetall`. This package does not import `redis`, so there
is no extra: install the client your project already uses.

The usual production setup is
`CompositeFeatureFlagBackend([RedisFeatureFlagBackend(redis), EnvFeatureFlagBackend()])`:
the default comes from the environment, and a Redis override holds for every
replica.

!!! info "In `tempest-fastapi-sdk`"
    The SDK re-exports these classes and adds `make_flag_dependency`, which
    closes a FastAPI route with `404` while the flag is off. That part
    depends on FastAPI and stays there.

## Recap

- `FeatureFlags(backend, default=False)`: `is_enabled`, `enable`,
  `disable`, `set`, `all`.
- A flag with no value in any backend falls back to the service default, or
  the call's `default=`.
- `EnvFeatureFlagBackend` is read-only; the composite skips that layer and
  writes to the next.
