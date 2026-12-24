---
description: "Use para medir tempo por função, bloco ou classe inteira; contém timed, instrument_layer, threshold_ms, spans do OpenTelemetry e o acumulador por camada."
---

# Tempo por camada

Um trabalho lento leva 480 ms e você só vê o total. Falta saber se o tempo
ficou na regra de negócio, no banco ou numa chamada externa. O `timed` mede
uma função ou um bloco; o `instrument_layer`, uma classe inteira; e o
acumulador soma tudo por camada.

## Medir uma função com `@timed`

Use `@timed` para uma operação pontual, síncrona ou assíncrona. Cada chamada
emite um log estruturado com `layer`, `op`, `duration_ms` e `outcome` (`"ok"`
ou `"error"`) no logger `tempest.timing` (`DEFAULT_TIMING_LOGGER`).

```python
import asyncio

from tempest_common.logging import configure_logging
from tempest_common.metrics import timed

configure_logging(level="INFO", file_output=False)


@timed("service", op="calculate_discount")
def calculate_discount(subtotal_cents: int, pct: float) -> int:
    """Calcula o desconto em centavos."""
    return int(subtotal_cents * pct)


@timed("repository", op="fetch_order_items")
async def fetch_order_items(order_id: str) -> list[str]:
    """Busca os itens de um pedido."""
    await asyncio.sleep(0.01)
    return [f"{order_id}-item-1"]


async def main() -> None:
    print(calculate_discount(10_000, 0.1))  # 1000
    print(await fetch_order_items("ord-42"))  # ['ord-42-item-1']


asyncio.run(main())
```

O decorador preserva o tipo da função: o `mypy` continua vendo `int` e
`list[str]`.

### Só as lentas: `threshold_ms`

Use `threshold_ms` para logar só a chamada que passa do limite. Quem levanta
exceção é **sempre** logado, em `error_level` (padrão `ERROR`), mesmo abaixo
do limite.

```python
import logging

from tempest_common.metrics import timed


class Capture(logging.Handler):
    """Guarda as mensagens emitidas."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Guarda nível e operação."""
        self.seen.append(f"{record.levelname} {getattr(record, 'op', '')}")


capture: Capture = Capture()
logger: logging.Logger = logging.getLogger("tempest.timing")
logger.addHandler(capture)
logger.propagate = False
logger.setLevel(logging.INFO)


@timed("external", op="charge", threshold_ms=1000.0)
def charge(cents: int) -> int:
    """Recusa valor negativo."""
    if cents < 0:
        raise ValueError("valor negativo")
    return cents


charge(100)
try:
    charge(-1)
except ValueError:
    pass
print(capture.seen)  # ['ERROR charge']
```

### Um trecho

`timed` também é context manager, síncrono e assíncrono; nessa forma `op` é
obrigatório, e sem ele entrar no bloco levanta `ValueError`. Uma instância
mede um bloco por vez: entrar de novo antes de sair levanta `RuntimeError`,
então crie uma por bloco, como `with timed(...):` já faz. Com `sink=`, a
medição vai também para um [destino de métrica](metrics.md).

## Uma classe inteira: `@instrument_layer`

Use `@instrument_layer` para cronometrar todo método público sem repetir
`@timed`.

```python
import asyncio

from tempest_common.metrics import RecordingSink, instrument_layer

sink: RecordingSink = RecordingSink()


class BaseRepository:
    """Uma base compartilhada."""

    async def get_by_id(self, item_id: int) -> str:
        """Busca por id."""
        return f"item-{item_id}"


@instrument_layer("repository", sink=sink)
class ItemRepository(BaseRepository):
    """Herda o get_by_id e acrescenta o list."""

    async def list(self) -> list[str]:
        """Lista tudo."""
        return []

    def to_response(self, item: str) -> str:
        """Síncrono: fica de fora por padrão."""
        return item


async def main() -> None:
    repository: ItemRepository = ItemRepository()
    await repository.get_by_id(7)
    await repository.list()
    repository.to_response("x")
    print([record.key for record in sink.records])  # ['repository.ItemRepository.get_by_id', 'repository.ItemRepository.list']


asyncio.run(main())
```

* **Método herdado entra com o nome da subclasse**, sem mudar a base.
* **Só `async def` por padrão.** `include_sync=True` inclui os síncronos e
  `exclude=` pula nomes.
* **Sem envolvimento duplo.** Método já decorado com `@timed` mantém a própria
  configuração.
* Métodos `_privados`, dunders, `@property` e geradores ficam intactos;
  `@classmethod` e `@staticmethod` continuam descritores.

## Somar o tempo por camada

Use `start_layer_timings`, `get_layer_timings` e `clear_layer_timings` em volta
de uma unidade de trabalho (um job, uma mensagem) para saber quanto foi gasto
em cada camada.

```python
import asyncio

from tempest_common.metrics import (
    clear_layer_timings,
    get_layer_timings,
    start_layer_timings,
    timed,
)


@timed("repository", op="load")
async def load() -> None:
    """Simula uma consulta."""
    await asyncio.sleep(0.01)


@timed("service", op="sync_catalog")
async def sync_catalog() -> None:
    """Consulta duas vezes."""
    await load()
    await load()


async def run_job() -> dict[str, float]:
    """Executa o trabalho dentro de um escopo de medição."""
    token = start_layer_timings()
    try:
        await sync_catalog()
        return get_layer_timings() or {}
    finally:
        clear_layer_timings(token)


timings: dict[str, float] = asyncio.run(run_job())
print(sorted(timings))  # ['repository', 'service']
print(timings["service"] >= timings["repository"])  # True
```

As camadas são **inclusivas**: `service` contém o tempo do `repository` que ele
chamou. O acumulador mora num `ContextVar`, então tasks concorrentes não se
misturam. Uma chamada abaixo de `threshold_ms` não gera linha de log, mas entra
na soma. Fora de um escopo, `get_layer_timings()` devolve `None`.

## OpenTelemetry

Com o pacote `opentelemetry` instalado, cada chamada abre um span
`"<layer>.<op>"` com os atributos `tempest.layer` e `tempest.op`, marcado como
`ERROR` quando levanta. O `JSONFormatter` de
[`tempest_common.logging`](logging.md) põe `trace_id` e `span_id` na linha.
Sem o pacote, nenhum span é aberto e o resto funciona igual. Este pacote não
tem extra para ele: use o que o seu projeto já instala.

!!! info "No `tempest-fastapi-sdk`"
    O `AccessLogMiddleware(include_layer_timings=True)` abre e fecha o escopo a
    cada requisição e põe o resumo `layers` na linha do access log.

## Recapitulando

- `@timed("service", op=..., threshold_ms=...)` mede e loga função sync ou
  async; `with timed(...)` e `async with timed(...)` medem um trecho.
- `@instrument_layer("repository")` mede os métodos públicos da classe,
  herdados inclusive, sem mudar a base.
- `start_layer_timings`/`get_layer_timings`/`clear_layer_timings` somam por
  camada; as camadas são inclusivas.
- `sink=` leva cada medição a um [`MetricSink`](metrics.md).
