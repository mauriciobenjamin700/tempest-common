---
description: "O ContextVar do request id: como gravar, ler e limpar, e por que o SDK e o cliente HTTP precisam do mesmo objeto."
---

# Contexto

`request_id_ctx` é um `ContextVar` com o id de correlação da requisição em
andamento. Cada task do `asyncio` enxerga o próprio valor.

## Gravar, ler, limpar

```python
import asyncio

from tempest_common.context import clear_request_id, get_request_id, set_request_id


async def handle(request_id: str) -> str | None:
    token = set_request_id(request_id)
    try:
        await asyncio.sleep(0)
        return get_request_id()
    finally:
        clear_request_id(token)


async def main() -> None:
    print(await asyncio.gather(handle("req-a"), handle("req-b")))  # ['req-a', 'req-b']
    print(get_request_id())  # None


asyncio.run(main())
```

As duas requisições rodaram juntas e cada uma leu o próprio id. Fora delas,
`get_request_id()` devolve `None`.

## Quem escreve e quem lê

- **Escreve:** a camada web. No `tempest-fastapi-sdk` é o
  `RequestIDMiddleware`; num projeto Django, um middleware seu que chame
  `set_request_id` e `clear_request_id`.
- **Lê:** o [`HTTPClient`](http.md), que repassa o id no header
  `X-Request-ID` das chamadas de saída, e o formatter de log do SDK.

!!! danger "Um objeto só"
    Escritor e leitor precisam ver o **mesmo** `ContextVar`. O
    `tempest-fastapi-sdk` reexporta este objeto em
    `tempest_fastapi_sdk.core.context`; não crie outro `ContextVar` com o
    mesmo propósito.

## Recapitulando

- `set_request_id` devolve um token; `clear_request_id(token)` restaura.
- `get_request_id()` é `None` fora de uma requisição.
