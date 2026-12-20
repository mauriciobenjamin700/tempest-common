---
description: "Cache Redis sem framework: AsyncRedisManager sobre AsyncResourceLifecycle, @cached com chave fiel e invalidação atômica por tag/namespace."
---

# Cache

Primitivas de cache sobre Redis em `tempest_common.cache`, sem depender de
FastAPI ou SQLAlchemy. O pacote `redis` é opcional e entra no extra
`[redis]` (mesmo piso `>=8.1.0` do `[cache]` do `tempest-fastapi-sdk`):

```bash
uv add "tempest-common[redis]"
```

Sem o extra, `import tempest_common.cache` funciona; o `redis.asyncio` só
é importado em `AsyncRedisManager.connect()`.

## Exemplo completo

O exemplo roda contra o `fakeredis`; o `CacheInvalidator` usa um script Lua,
então instale o `fakeredis` com o extra `lua` (`uv add --dev "fakeredis[lua]"`).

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

## O que vem no subpacote

- `AsyncRedisManager`: herda de `AsyncResourceLifecycle`, gerencia
  `connect()`, `disconnect()`, `is_connected`, `async with manager:`,
  `lifespan()`, `get_client_context()`, `client_dependency()`,
  `health_check()` e `client_proxy` (handle estável entre reconexões, com
  senha mascarada no `repr`).
- `@cached`: decorador assíncrono com TTL (`0` persiste sem expirar),
  `key_prefix`, `skip_cache`, `key_builder`, `namespace` e `tags`. A chave
  padrão codifica os dados (Pydantic, `SecretStr`, dataclass, `UUID`,
  `Decimal`, `Enum`, `datetime`) em vez de `str()` e ignora `self`/`cls`.
- `CacheInvalidator`: remove entradas por `invalidate_namespace`,
  `invalidate_tag`, `invalidate_tags` ou `invalidate_keys`.
- `namespace_registry_key` e `tag_registry_key`: geram as chaves dos
  conjuntos de registro (`<prefix>__ns__:<namespace>` e
  `<prefix>__tag__:<tag>`).

!!! info "No `tempest-fastapi-sdk`"
    O `AsyncRedisManager` do SDK acrescenta `lifespan_dependency`
    (`Depends(..., scope="lifespan")`), que depende do FastAPI e fica lá.

## Atomicidade

Quando há `namespace` ou `tags`, `@cached` grava o valor e os conjuntos de
registro na mesma transação `MULTI`/`EXEC`, e `CacheInvalidator` lê os
conjuntos, remove os membros em lotes de 1000 e apaga os registros em um
único script Lua.

## Recapitulando

- Instale `[redis]` quando chamar `connect()`; o import base não exige o
  cliente.
- Use `async with manager:` ou `manager.lifespan()` para abrir e fechar.
- Use `client_proxy` quando precisar passar o cliente antes do `connect()`.
- Passe o mesmo `key_prefix` para `@cached` e `CacheInvalidator`.
