---
description: "HTTPClient com retry, circuit breaker e X-Request-ID; RetryPolicy e async_retry; a proteção anti-SSRF do egress; e form_encode para API form-encoded."
---

# HTTP

Quatro peças para falar com o mundo de fora:

1. `HTTPClient` — `httpx.AsyncClient` com retry, circuit breaker e
   `X-Request-ID`.
2. `RetryPolicy` + `async_retry` — o backoff, para qualquer `async def`.
3. `pin_public_address` / `is_public_address` — recusar destino dentro da
   rede do próprio servidor (SSRF).
4. `form_encode` — corpo aninhado para API que só aceita formulário.

## `HTTPClient`

O exemplo usa `httpx.MockTransport` para rodar sem rede: o servidor falso
responde `503` duas vezes e `200` na terceira.

```python
import asyncio

import httpx

from tempest_common.context import clear_request_id, set_request_id
from tempest_common.http import HTTPClient, RetryPolicy

attempts: list[int] = []


def handler(request: httpx.Request) -> httpx.Response:
    attempts.append(1)
    if len(attempts) < 3:
        return httpx.Response(503)
    return httpx.Response(200, json={"request_id": request.headers.get("X-Request-ID")})


async def main() -> None:
    token = set_request_id("req-42")
    try:
        async with HTTPClient(
            base_url="https://api.example.test",
            retry_policy=RetryPolicy(max_attempts=3, backoff_initial_seconds=0.01),
            transport=httpx.MockTransport(handler),
        ) as client:
            response: httpx.Response = await client.get("/orders")
    finally:
        clear_request_id(token)
    print(response.status_code, len(attempts))  # 200 3
    print(response.json())  # {'request_id': 'req-42'}


asyncio.run(main())
```

- O cliente tentou três vezes, com backoff, e devolveu o `200`.
- O header `X-Request-ID` saiu com o id do [contexto](context.md).
- Depois de `failure_threshold` falhas seguidas num host (padrão `5`), o
  circuito abre e as chamadas levantam `CircuitOpenError` até passar
  `recovery_seconds`.

!!! tip "Só repete o que é seguro repetir"
    Corpo que se consome na primeira tentativa (objeto de arquivo, gerador)
    não é repetido; `bytes`, `str`, `json` e `data` são.

## `RetryPolicy` e `async_retry`

```python
import asyncio

from tempest_common.http import RetryPolicy, async_retry

calls: list[int] = []


@async_retry(RetryPolicy(max_attempts=4, backoff_initial_seconds=0.01), (ConnectionError,))
async def connect(url: str) -> str:
    calls.append(1)
    if len(calls) < 3:
        raise ConnectionError(f"{url} is down")
    return "connected"


async def main() -> None:
    print(await connect("amqp://broker"), len(calls))  # connected 3


asyncio.run(main())
```

Cada nova tentativa grava um `WARNING`; quando o orçamento acaba, um `ERROR`
e a **última** exceção sobe como ela é. `logger=` aceita um `logging.Logger`
ou qualquer objeto com `warning` e `error` (o `LogUtils` do SDK, por exemplo).

| Campo | Padrão |
| --- | --- |
| `max_attempts` | `3` |
| `backoff_initial_seconds` | `0.5` |
| `backoff_max_seconds` | `8.0` |
| `retry_on_read_timeout` | `True` |

## Egress: anti-SSRF

Quando a URL vem de outra pessoa (um webhook cadastrado, uma página que o
RAG vai buscar), o destino pode ser `127.0.0.1` ou o endpoint de metadados
da nuvem.

```python
import asyncio
from collections.abc import Sequence

from tempest_common.http import NonPublicAddressError, is_public_address, pin_public_address


async def fake_dns(host: str) -> Sequence[str]:
    return {"api.example.test": ["93.184.216.34"], "rebind.test": ["10.0.0.5"]}[host]


async def main() -> None:
    print(is_public_address("169.254.169.254"))  # False
    print(is_public_address("::ffff:127.0.0.1"))  # False
    print(await pin_public_address("api.example.test", fake_dns))  # 93.184.216.34
    try:
        await pin_public_address("rebind.test", fake_dns)
    except NonPublicAddressError as error:
        print(error, error.literal)  # non-public destination 'rebind.test' False


asyncio.run(main())
```

- `is_public_address` recusa loopback, rede privada, link-local, CGNAT,
  multicast e as formas IPv6 que carregam um IPv4 interno.
- `pin_public_address` resolve o nome **uma vez**, exige que **todo**
  endereço da resposta seja público e devolve o IP para conectar — uma
  resposta de DNS que muda depois da checagem não chega à conexão.
- Em produção, passe `system_resolver` como resolver.

## Corpo de formulário: `form_encode`

A Stripe (e outras APIs) recebe escrita em
`application/x-www-form-urlencoded`, com objeto aninhado em notação de
colchete. `form_encode` achata o dict:

```python
from decimal import Decimal

from tempest_common.http import form_encode

fields: dict[str, str] = form_encode(
    {
        "amount": Decimal("10.50"),
        "metadata": {"user_id": 42},
        "items": [{"price": "price_123", "quantity": 2}],
        "paid": True,
        "note": None,
    }
)
for name, value in fields.items():
    print(name, value)
```

```text
amount 10.50
metadata[user_id] 42
items[0][price] price_123
items[0][quantity] 2
paid true
```

- Passe o resultado em `data=` do `HTTPClient` ou do `httpx`.
- `None` **some**, em vez de virar `""`: nessas APIs a string vazia limpa o
  campo. `0` e `""` são mandados.
- Booleano vira `true`/`false`, `Enum` vira o valor, data vira ISO 8601 e
  `Decimal` mantém o texto exato.

## Recapitulando

- `HTTPClient` para chamadas HTTP com retry e request id.
- `async_retry` para repetir qualquer corrotina.
- `pin_public_address` antes de conectar numa URL que você não escolheu.
- `form_encode` em `data=` quando a API só aceita formulário.
