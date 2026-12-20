---
description: "Framework-free Redis cache: AsyncRedisManager over AsyncResourceLifecycle, @cached with data-faithful keys and atomic tag/namespace invalidation."
---

# Cache

Redis-backed cache primitives in `tempest_common.cache`, with no FastAPI
or SQLAlchemy dependency. The `redis` package is optional and lives in the
`[redis]` extra (same `>=8.1.0` floor as `tempest-fastapi-sdk[cache]`):

```bash
uv add "tempest-common[redis]"
```

Without the extra, `import tempest_common.cache` still works;
`redis.asyncio` is imported lazily inside `AsyncRedisManager.connect()`.

## Complete example

The example runs against `fakeredis`; `CacheInvalidator` uses a Lua script,
so install `fakeredis` with the `lua` extra (`uv add --dev "fakeredis[lua]"`).

```python
import asyncio
from types import SimpleNamespace
from unittest.mock import patch

import fakeredis.aioredis

from tempest_common.cache import (
    AsyncRedisManager,
    CacheInvalidator,
    cached,
    namespace_registry_key,
    tag_registry_key,
)


async def main() -> None:
    manager: AsyncRedisManager = AsyncRedisManager("redis://:s3cret@cache.local:6379/0")
    print(repr(manager.client_proxy))  # <redis client proxy redis://:***@cache.local:6379/0>

    fake_module: SimpleNamespace = SimpleNamespace(Redis=fakeredis.aioredis.FakeRedis)
    with patch("tempest_common.cache.redis_manager._require_redis", return_value=fake_module):
        async with manager:
            calls: int = 0

            @cached(
                manager,
                ttl=60,
                key_prefix="users:",
                namespace="profiles",
                tags=lambda args, kwargs: [f"user:{args[0]}"],
            )
            async def get_profile(user_id: int) -> dict[str, int]:
                nonlocal calls
                calls += 1
                return {"id": user_id}

            print(await get_profile(7))  # {'id': 7}
            print(await get_profile(7))  # {'id': 7}
            print(calls)  # 1

            print(namespace_registry_key("users:", "profiles"))  # users:__ns__:profiles
            print(tag_registry_key("users:", "user:7"))  # users:__tag__:user:7

            invalidator: CacheInvalidator = CacheInvalidator(manager, key_prefix="users:")
            print(await invalidator.invalidate_tag("user:7"))  # 1

            print(await get_profile(7))  # {'id': 7}
            print(calls)  # 2

    print(manager.is_connected)  # False


asyncio.run(main())
```

## What is in this subpackage

- `AsyncRedisManager`: inherits `AsyncResourceLifecycle`, exposing
  `connect()`, `disconnect()`, `is_connected`, `async with manager:`,
  `lifespan()`, `get_client_context()`, `client_dependency()`,
  `health_check()` and `client_proxy` (a stable handle across reconnects
  whose `repr` masks passwords).
- `@cached`: async decorator with TTL (`0` stores without expiry),
  `key_prefix`, `skip_cache`, `key_builder`, `namespace` and `tags`. The
  default key encodes argument data (Pydantic models, `SecretStr`,
  dataclasses, `UUID`, `Decimal`, `Enum`, `datetime`) instead of `str()`
  and excludes `self`/`cls`.
- `CacheInvalidator`: drops entries via `invalidate_namespace`,
  `invalidate_tag`, `invalidate_tags` or `invalidate_keys`.
- `namespace_registry_key` and `tag_registry_key`: build the registry set
  keys (`<prefix>__ns__:<namespace>` and `<prefix>__tag__:<tag>`).

!!! info "In `tempest-fastapi-sdk`"
    The SDK's `AsyncRedisManager` adds `lifespan_dependency`
    (`Depends(..., scope="lifespan")`), which depends on FastAPI and
    stays there.

## Atomicity

When `namespace` or `tags` are provided, `@cached` writes the value and
its registry memberships inside a single `MULTI`/`EXEC` transaction, and
`CacheInvalidator` reads the registries, deletes members in batches of
1000 and deletes the registries inside a single Lua script.

## Recap

- Install `[redis]` when calling `connect()`; importing the module does
  not require it.
- Use `async with manager:` or `manager.lifespan()` to open and close.
- Use `client_proxy` whenever a handle must be built before `connect()`.
- Pass the same `key_prefix` to `@cached` and `CacheInvalidator`.
