---
description: "Use para medir trechos e dependências externas num destino só; contém MetricSink, FanOutSink, RecordingSink, PrometheusSink, DependencyMetrics e como escrever o seu sink."
---

# Métricas

Você quer ver no mesmo lugar a duração de um trecho, de um job e de uma
chamada a um provedor externo. Sem um destino comum, cada medidor fala com o
seu, e o trecho no meio de uma função vira um `time.perf_counter()` escrito à
mão.

O `MetricSink` é esse destino comum. Todo medidor de `tempest_common.metrics`
aceita um, e você troca o backend (Prometheus, Redis, memória) sem tocar no
código medido.

!!! info "Instalação"
    `timed`, `MetricSink`, `FanOutSink`, `RecordingSink`, `DependencyMetrics`
    e `RedisLatencyStore` funcionam com a base. O `PrometheusSink` pede
    `uv add "tempest-common[prometheus]"`, e as leituras da máquina,
    [`[metrics]`](host-metrics.md).

## Medir um trecho

Use `with timed(...)` ou `async with timed(...)` com `sink=` quando quiser a
duração de um trecho no destino.

```python
import asyncio

from tempest_common.metrics import RecordingSink, timed

sink: RecordingSink = RecordingSink()


async def ask_llm(model: str, prompt: str) -> str:
    """Simula a chamada a um provedor externo."""
    async with timed("llm", op="chat", sink=sink, labels={"model": model}):
        await asyncio.sleep(0.01)
        return f"resposta para {prompt!r}"


def render_report(rows: int) -> str:
    """Trecho síncrono medido no meio de uma função maior."""
    with timed("report", op="render", sink=sink):
        body: str = "\n".join(f"linha {i}" for i in range(rows))
    return body


async def main() -> None:
    await ask_llm("gpt-x", "oi")
    render_report(3)
    first, second = sink.records
    print(first.key, first.outcome, first.labels)  # llm.chat ok {'model': 'gpt-x'}
    print(second.key, second.outcome, second.labels)  # report.render ok {}


asyncio.run(main())
```

* A chave é `"<layer>.<op>"`. A parte antes do primeiro ponto é a **família**,
  que agrupa chaves parecidas.
* `labels` vai para o sink como está. Use só valores de baixa cardinalidade
  (modelo, provedor), nunca um id por requisição.
* `exemplar=` leva atributos livres desta medição (id da requisição) para um
  sink que guarda uma amostra da pior chamada. Valor que só existe dentro do
  bloco entra pelo `as`: `timer.exemplar["response_id"] = "r-1"`.
* `RecordingSink` guarda tudo em memória: serve para teste.

O decorador, o log de cada chamada e a soma por camada estão em
[Tempo por camada](timing.md).

## Como terminou: o `outcome`

Use o `outcome` para separar erro de timeout. O sink recebe um dos quatro
valores de `MetricOutcomeEnum`:

| `outcome` | Quando |
| --- | --- |
| `ok` | O bloco terminou sem exceção. |
| `error` | Qualquer outra exceção. |
| `timeout` | Exceção cuja classe, ou uma base, tem `Timeout` no nome: `TimeoutError`, `httpx.ReadTimeout`, o `APITimeoutError` de clientes no estilo OpenAI. |
| `cancelled` | `asyncio.CancelledError`. |

```python
import asyncio

from tempest_common.metrics import RecordingSink, timed

sink: RecordingSink = RecordingSink()


async def main() -> None:
    try:
        async with timed("ext", op="timeout", sink=sink):
            async with asyncio.timeout(0.01):
                await asyncio.sleep(1)
    except TimeoutError:
        pass
    try:
        async with asyncio.timeout(0.01):
            async with timed("ext", op="cancelled", sink=sink):
                await asyncio.sleep(1)
    except TimeoutError:
        pass
    print([record.outcome for record in sink.records])  # ['timeout', 'cancelled']


asyncio.run(main())
```

No segundo caso o prazo está **fora** do bloco do `timed`, então o que chega
ao bloco é o cancelamento. Para contar como `timeout`, ponha o `timed` por
fora do prazo.

## Prometheus

Use o `PrometheusSink` quando um endpoint seu já serve um registry do
`prometheus-client`. Cada chave vira um histograma em segundos,
`<namespace>_<chave>_duration_seconds`, com o rótulo `outcome` mais os
`labels`.

```python
import asyncio

from prometheus_client import CollectorRegistry, generate_latest

from tempest_common.metrics import PrometheusSink, timed

registry: CollectorRegistry = CollectorRegistry()
sink: PrometheusSink = PrometheusSink(
    registry,
    namespace="app",
    key_buckets={"llm.chat": (1.0, 5.0, 15.0, 30.0, 60.0, 120.0)},
)


async def main() -> None:
    async with timed("llm", op="chat", sink=sink, labels={"model": "gpt-x"}):
        await asyncio.sleep(0.01)
    sink.set_gauge("pool.in_use", 3.0)
    lines: list[str] = generate_latest(registry).decode().splitlines()
    print([line for line in lines if "seconds_count" in line][0])  # app_llm_chat_duration_seconds_count{model="gpt-x",outcome="ok"} 1.0
    print([line for line in lines if line.startswith("app_pool")][0])  # app_pool_in_use 3.0


asyncio.run(main())
```

* **`registry` é obrigatório.** Passe o que o seu endpoint serve; assim a
  série nunca cai num registry que ninguém raspa.
* **A chave vira nome.** Todo trecho fora de `[a-zA-Z0-9_]` vira um `_`
  (`metric_name_for`). Duas chaves que dão o mesmo nome (`llm.chat` e
  `llm-chat`) levantam `ValueError` na segunda.
* **Faixas por chave.** `buckets=` vale para toda chave; `key_buckets` dá a
  uma chave faixas próprias. O padrão é o do `prometheus-client` (5 ms a 10 s).
* **Rótulos fixos por chave.** Uma chamada com outros nomes de rótulo levanta
  `ValueError`. O `timed` pega esse erro, loga em `tempest.metrics` e segue: o
  seu código não vê nada.
* **`outcome` é reservado** como nome de rótulo.

`FanOutSink(a, b)` manda cada chamada para vários sinks, em ordem. Um sink que
levanta é logado, e os seguintes recebem a chamada mesmo assim.

## Dependências externas: `DependencyMetrics`

Use o `DependencyMetrics` para ter latência, status e timeout **por
dependência**. `transport("nome")` é um transport do `httpx`;
`track("nome", op="...")` mede um bloco para o que não é `httpx`.

```python
import asyncio
import time

import httpx

from tempest_common.metrics import DependencyMetrics, RecordingSink

sink: RecordingSink = RecordingSink()
deps: DependencyMetrics = DependencyMetrics(sink)


def fake_gateway(request: httpx.Request) -> httpx.Response:
    """Simula o gateway: 200 para cobrança, timeout para estorno."""
    if request.url.path.startswith("/refunds"):
        raise httpx.ReadTimeout("sem resposta", request=request)
    return httpx.Response(200, json={"id": "ch_1"}, request=request)


def send_email_blocking(to: str) -> None:
    """Simula um cliente SMTP síncrono."""
    time.sleep(0.01)


async def main() -> None:
    transport: httpx.AsyncBaseTransport = deps.transport(
        "payments", inner=httpx.MockTransport(fake_gateway)
    )
    async with httpx.AsyncClient(
        base_url="https://api.gateway.test", transport=transport
    ) as client:
        await client.post("/charges/123?token=segredo")
        try:
            await client.post("/refunds/123")
        except httpx.ReadTimeout:
            pass
    async with deps.track("smtp", op="send"):
        await asyncio.to_thread(send_email_blocking, "ana@example.com")
    for record in sink.records:
        print(record.key, record.outcome, sorted(record.labels.items()))


asyncio.run(main())
```

Imprime:

```text
dep.payments ok [('host', 'api.gateway.test'), ('method', 'POST'), ('status_class', '2xx')]
dep.payments timeout [('host', 'api.gateway.test'), ('method', 'POST'), ('status_class', 'none')]
dep.smtp ok [('op', 'send')]
```

* **A chave é `"dep.<nome>"`**, com o nome lógico que você deu. Path e query
  não entram em lugar nenhum. O nome aceita letras, dígitos, `_` e `-`; uma
  URL levanta `ValueError`.
* **Por ser transport, e não event hook,** ele conta também o timeout e a
  conexão recusada, que não têm resposta.
* **O `outcome`** é `error` para resposta `5xx`. Um `4xx` é a dependência
  respondendo, então sai `ok` com `status_class="4xx"`.
* **Um nome, um tipo.** O mesmo nome em `transport` e em `track` levanta
  `ValueError`, porque os rótulos diferem.
* **A duração vai até os headers da resposta** (ou até a exceção).
* O tempo entra também na camada `"dep"` do
  [acumulador por camada](timing.md#somar-o-tempo-por-camada). Com
  `per_name_layer=True`, entra ainda em `"dep.<nome>"`, para dizer qual
  dependência segurou o trabalho.

O transport também entra no `HTTPClient` deste pacote, por
`HTTPClient(transport=deps.transport("payments"))`: cada tentativa do retry é
uma medição. Com transport próprio o `httpx` não aplica `verify_tls`, `limits`
nem `http2`; essas opções vão no `inner`. Para `httpx.Client` síncrono, use
`deps.sync_transport("geocoder")`.

## Escrever o seu sink

Use um sink próprio quando o destino não é nenhum dos prontos. O contrato é um
`Protocol` com dois métodos **síncronos** que **não fazem I/O**: eles rodam
dentro do trecho medido. Acumule em memória e descarregue num loop seu.

```python
import asyncio
from collections.abc import Mapping

from pydantic import JsonValue

from tempest_common.metrics import MetricSink, timed


class BufferedSink:
    """Acumula em memória; um loop próprio descarrega o buffer."""

    def __init__(self) -> None:
        self.buffer: list[tuple[str, float, str]] = []

    def record(
        self,
        key: str,
        duration_ms: float,
        /,
        *,
        outcome: str = "ok",
        labels: Mapping[str, str] | None = None,
        exemplar: Mapping[str, JsonValue] | None = None,
    ) -> None:
        """Só guarda: nada de I/O no caminho medido."""
        self.buffer.append((key, duration_ms, outcome))

    def set_gauge(
        self,
        key: str,
        value: float,
        /,
        *,
        labels: Mapping[str, str] | None = None,
    ) -> None:
        """Gauges não interessam a este sink."""

    async def flush(self) -> int:
        """Descarrega o buffer (aqui, só conta) e o esvazia."""
        drained: int = len(self.buffer)
        self.buffer.clear()
        return drained


async def main() -> None:
    sink: BufferedSink = BufferedSink()
    print(isinstance(sink, MetricSink))  # True
    for _ in range(2):
        async with timed("llm", op="chat", sink=sink):
            await asyncio.sleep(0)
    print(await sink.flush())  # 2


asyncio.run(main())
```

Os parâmetros obrigatórios são posicionais (`/`), então você os chama como
quiser; os opcionais são keyword-only e fazem parte do contrato pelo nome.

!!! info "No `tempest-fastapi-sdk`"
    O SDK acrescenta o que depende do FastAPI e do SQLAlchemy: middlewares de
    latência e de access log, as rotas `/metrics` e `/latency`, `PoolMetrics`
    e o `LatencyRollup` (histórico no banco). Todos escrevem num `MetricSink`.

## Recapitulando

- `timed(..., sink=...)` manda a duração para um `MetricSink`, com chave
  `"<layer>.<op>"`, `labels`, `exemplar` e um `outcome` que separa `error`,
  `timeout` e `cancelled`.
- `PrometheusSink(registry)` escreve em histogramas; `FanOutSink` manda para
  vários destinos; `RecordingSink` serve a testes.
- `DependencyMetrics` mede dependências por nome lógico: `transport(...)` para
  `httpx`, `track(...)` para o resto.
- Próximos passos: [Latência no Redis](latency-store.md),
  [Tempo por camada](timing.md), [Métricas do host](host-metrics.md), [Métricas de produto](product-metrics.md) e
  [Atraso do event loop](loop-lag.md).
