---
description: "ModelLifecycle para modelos em memória com threads e AsyncResourceLifecycle para recursos assíncronos gerenciados com async with."
---

# Ciclo de vida

Este subpacote reúne dois contratos sem framework:

- `ModelLifecycle`: carrega um modelo em memória uma vez entre várias
  threads e solta com segurança.
- `AsyncResourceLifecycle`: contrato assíncrono (`is_connected`,
  `connect()`, `disconnect()`, `lifespan()` e `async with`) para recursos
  de processo, como clientes Redis ou pools de banco.

## Exemplo de `ModelLifecycle`

Um modelo grande (pesos de rede neural, um índice) é caro de carregar.
Duas coisas dão errado quando cada classe resolve isso sozinha:

- **Corrida na partida a frio:** três requisições chegam juntas, as três
  veem "não carregado" e as três carregam.
- **Descarregar no meio de uma chamada:** o relógio de ociosidade só anda
  quando a chamada termina, e uma chamada longa parece ociosa.

`ModelLifecycle` resolve as duas num lugar só.

```python
import threading

from tempest_common.lifecycle import ModelLifecycle


class Translator:
    def __init__(self) -> None:
        self.model: dict[str, str] | None = None
        self.builds: int = 0
        self.lifecycle: ModelLifecycle = ModelLifecycle(
            build=self._build,
            release=self._release,
            is_loaded=lambda: self.model is not None,
        )

    def _build(self) -> None:
        self.builds += 1
        self.model = {"hello": "olá"}

    def _release(self) -> None:
        self.model = None

    def translate(self, word: str) -> str:
        with self.lifecycle.use():
            assert self.model is not None
            return self.model.get(word, word)


translator: Translator = Translator()
threads: list[threading.Thread] = [
    threading.Thread(target=translator.translate, args=("hello",)) for _ in range(8)
]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(translator.builds)  # 1
print(translator.lifecycle.unload())  # True
print(translator.model)  # None
```

Oito threads chamaram `translate` ao mesmo tempo e o modelo foi construído
**uma** vez.

## Exemplo de `AsyncResourceLifecycle`

```python
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from tempest_common.lifecycle import AsyncResourceLifecycle


class Pool(AsyncResourceLifecycle[dict[str, bool]]):
    def __init__(self) -> None:
        self._conn: dict[str, bool] | None = None

    @property
    def is_connected(self) -> bool:
        return self._conn is not None

    async def connect(self) -> None:
        if self._conn is None:
            self._conn = {"open": True}

    async def disconnect(self) -> None:
        self._conn = None

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[dict[str, bool]]:
        await self.connect()
        try:
            assert self._conn is not None
            yield self._conn
        finally:
            await self.disconnect()


async def main() -> None:
    pool: Pool = Pool()
    print(pool.is_connected)  # False
    async with pool as conn:
        print(pool.is_connected)  # True
        print(conn)  # {'open': True}
    print(pool.is_connected)  # False


asyncio.run(main())
```

!!! info "No `tempest-fastapi-sdk`"
    O `LifespanDependencyMixin` do SDK acrescenta apenas o adaptador
    `lifespan_dependency` (`Depends(..., scope="lifespan")`) do FastAPI.

## Regras

- `use()` registra a chamada, carrega se preciso e, ao sair, roda um
  descarregamento que estava esperando.
- `unload()` durante uma chamada devolve `False` e fica pendente; o modelo
  sai quando a última chamada termina.
- `unload_if_idle(segundos)` nunca adia: com chamada em andamento, `False`.
- `build`, `release` e `is_loaded` são do dono — o `ModelLifecycle` só
  decide **quando** chamar.
- Em `AsyncResourceLifecycle`, cada entrada via `async with` é rastreada
  por instância e por `asyncio.Task`, então entradas aninhadas e
  concorrentes fecham o contexto certo sem estado global.

!!! tip "Tarefa avulsa ou periódica"
    `spawn_background` e `run_periodically`, do mesmo subpacote, têm página
    própria: [Tarefas em segundo plano](background.md).

## Recapitulando

- Envolva cada uso do modelo em `with lifecycle.use():`.
- `load()`, `unload()` e `unload_if_idle()` são seguros entre threads.
- Subclasses de `AsyncResourceLifecycle` implementam `is_connected`,
  `connect()`, `disconnect()` e `lifespan()`, e ganham `async with` de
  graça.
