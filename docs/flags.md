---
description: "Feature flags sem framework: backends de memória, variável de ambiente e Redis, em camadas, atrás do serviço FeatureFlags."
---

# Feature flags

Ligar e desligar uma funcionalidade sem deploy. O `FeatureFlags` responde
`is_enabled("nome")` sobre um backend plugável:

- `MemoryFeatureFlagBackend`: no processo, para teste e desenvolvimento.
- `EnvFeatureFlagBackend`: só leitura, de variável de ambiente
  (`FEATURE_NEW_CHECKOUT=true` é a flag `new_checkout`).
- `RedisFeatureFlagBackend`: um hash do Redis, que toda réplica vê na hora.
- `CompositeFeatureFlagBackend`: empilha backends; o primeiro que tem valor
  ganha, e a escrita vai para o primeiro que aceita escrever.

## Exemplo completo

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

O `RedisFeatureFlagBackend` recebe o cliente pronto
(`redis.asyncio.Redis`, com ou sem `decode_responses`) e só chama
`hget`/`hset`/`hgetall`. Este pacote não importa `redis`, então não há
extra: instale o cliente que o seu projeto já usa.

A montagem de produção costuma ser
`CompositeFeatureFlagBackend([RedisFeatureFlagBackend(redis), EnvFeatureFlagBackend()])`:
o padrão vem do ambiente, e um override no Redis vale para todas as réplicas.

!!! info "No `tempest-fastapi-sdk`"
    O SDK reexporta estas classes e acrescenta `make_flag_dependency`, que
    fecha uma rota do FastAPI com `404` quando a flag está desligada. Essa
    parte depende do FastAPI e fica lá.

## Recapitulando

- `FeatureFlags(backend, default=False)`: `is_enabled`, `enable`,
  `disable`, `set`, `all`.
- Flag sem valor em backend nenhum cai no padrão do serviço, ou no
  `default=` da chamada.
- `EnvFeatureFlagBackend` é só leitura; o composto pula a camada e escreve
  na próxima.
