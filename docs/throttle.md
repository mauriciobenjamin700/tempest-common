---
description: "Limite de tentativas: AttemptThrottle conta falhas por chave numa janela fixa sobre Redis ou InMemoryThrottleBackend, e recusa com TooManyRequestsError (429)."
---

# Limite de tentativas

`AttemptThrottle` conta **falhas** de uma ação (login, OTP, código de
verificação) por uma chave que você escolhe (`user_id`,
`f"{evento}:{ip}"`), numa janela fixa, e bloqueia depois de
`max_attempts`. Uso legítimo não é penalizado: só a falha conta.

## Instalação

Nenhum extra. O backend é injetado: qualquer objeto com os verbos async
`incr`/`expire`/`ttl`/`get`/`delete` serve — `redis.asyncio.Redis`, por
exemplo — ou o `InMemoryThrottleBackend` que vem junto.

## Exemplo completo

```python
import asyncio

from tempest_common.errors import TooManyRequestsError
from tempest_common.security import (
    AttemptThrottle,
    InMemoryThrottleBackend,
    ThrottleStatus,
    login_throttle_key,
)


async def main() -> None:
    throttle: AttemptThrottle = AttemptThrottle(
        InMemoryThrottleBackend(), max_attempts=2, window_seconds=900
    )
    key: str = login_throttle_key("Ana@Example.com ")
    print(key == login_throttle_key("ana@example.com"))  # True

    first: ThrottleStatus = await throttle.reserve(key)
    print(first.attempts, first.blocked)  # 1 False
    second: ThrottleStatus = await throttle.reserve(key)
    print(second.attempts, second.blocked)  # 2 True
    try:
        await throttle.reserve(key)
    except TooManyRequestsError as exc:
        print(exc.status_code, exc.details)  # 429 {'retry_after_seconds': 900}

    await throttle.reset(key)
    print((await throttle.status(key)).attempts)  # 0


asyncio.run(main())
```

## Reserve antes de conferir

`raise_if_blocked` → conferir → `hit` deixa uma rajada de requisições
concorrentes ler "não bloqueado" antes de qualquer uma ser contada.
`reserve` pega a vaga com o `INCR` atômico e recusa quando o orçamento
acabou; se a tentativa não foi falha, `reset` limpa a chave ou `release`
devolve só aquela vaga.

## A recusa

`reserve` e `raise_if_blocked` levantam `TooManyRequestsError` (`429`) por
`make_error`, com `retry_after_seconds` em `details`. Não há resposta HTTP
aqui para levar o header `Retry-After`: a camada web que registra a sua
classe lê o valor de `details`. Passe `exception=` com uma subclasse que
tenha `code` próprio (`LOGIN_THROTTLED`) para o cliente distinguir esta
recusa de outro `429`.

!!! info "O contrato do `exception=`"
    Com o padrão (`TooManyRequestsError`), a recusa sai de `make_error`, e a
    classe que uma camada web registrou é a que sobe. Uma classe passada em
    `exception=` é chamada direto, como
    `exception(message=message, retry_after_seconds=n)`: a chamada que o
    `tempest-fastapi-sdk` 1.3.3 fazia, então uma subclasse cujo `__init__`
    aceita só `(message=None, *, retry_after_seconds=None)` continua
    funcionando. O `TooManyRequestsError` aceita essa forma, guarda o valor em
    `details["retry_after_seconds"]` e no atributo `retry_after_seconds`.

Com `fail_open=True` (padrão), um erro do backend vira "permitido" em vez
de travar todo mundo numa queda do cache.

!!! warning "O backend em memória vale por processo"
    Cada worker tem o seu dicionário, então o limite real é
    `max_attempts * workers`. Mais de um processo pede um backend
    compartilhado (Redis).

O `InMemoryThrottleBackend` guarda os prazos num heap: cada `incr` tira só
as chaves vencidas, sem varrer as vivas. Uma chave nova por requisição
anônima (um e-mail inventado por tentativa) não deixa o `hit` de outra
chave mais caro — o custo de uma escrita é `O(log n)`, não `O(n)`.

## Ver quem está bloqueado

`blocked()` lista as chaves sem orçamento, da espera mais longa para a mais
curta. A chave listada é a que `reset` recebe:

```python
import asyncio

from tempest_common.security import (
    AttemptThrottle,
    BlockedKey,
    InMemoryThrottleBackend,
)


async def main() -> None:
    throttle: AttemptThrottle = AttemptThrottle(
        InMemoryThrottleBackend(), max_attempts=1, window_seconds=900
    )
    await throttle.hit("login-ip:203.0.113.7")

    blocked: list[BlockedKey] = await throttle.blocked(prefix="login-ip:")
    print(blocked[0].key, blocked[0].retry_after_seconds)
    # login-ip:203.0.113.7 900

    await throttle.reset(blocked[0].key)
    print(await throttle.blocked())  # []


asyncio.run(main())
```

- Percorre as chaves do namespace (`SCAN` no Redis): serve para a tela de um
  operador, não para o caminho de uma requisição.
- `prefix` separa dois throttles com o mesmo `namespace` no mesmo Redis.
- Um erro do backend sobe mesmo com `fail_open=True`: lista vazia durante uma
  queda diria que ninguém está bloqueado.
- Backend sem `scan_iter` levanta `NotImplementedError`.
- `process_local` diz se a contagem é só deste processo.

## Recapitulando

- `AttemptThrottle(backend, max_attempts=, window_seconds=)`.
- `reserve` antes de conferir; `reset` no sucesso.
- `TooManyRequestsError` com `details["retry_after_seconds"]`.
- `blocked()` lista quem está bloqueado; `reset` libera.
- `login_throttle_key` normaliza e faz hash do e-mail.
