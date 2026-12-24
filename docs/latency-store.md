---
description: "Use para ter p50, p95, p99 e o pior caso com vários processos, sem Prometheus; contém RedisLatencyStore, faixas por família, gauges com histórico e a consolidação das janelas."
---

# Latência no Redis

Você quer p50, p95, p99, máximo e o pior caso de cada operação por janela de
tempo. Seu serviço roda com vários processos, e você não tem um Prometheus com
PromQL para consultar.

O `RedisLatencyStore` é um [`MetricSink`](metrics.md) que junta todos os
processos num histograma por janela, no Redis que você provavelmente já tem.

!!! info "Instalação"
    O store recebe o cliente pronto (`redis.asyncio.Redis`) e só chama `eval`.
    Este pacote não importa `redis`: instale o cliente que o seu projeto usa.
    Nos testes, `uv add --dev "fakeredis[lua]"` roda os scripts Lua.

## Gravar e ler

`record` só acumula em memória, sem I/O; `flush` manda o acumulado para o
Redis; `summarize` lê um intervalo.

```python
import asyncio
from datetime import UTC, datetime, timedelta

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import LatencySummary, RedisLatencyStore


async def main() -> None:
    redis: FakeAsyncRedis = FakeAsyncRedis()
    worker_a: RedisLatencyStore = RedisLatencyStore(redis)
    worker_b: RedisLatencyStore = RedisLatencyStore(redis)
    for ms in range(1, 101):
        worker_a.record("http.request", float(ms), labels={"route": "/items"})
        worker_b.record(
            "http.request",
            float(ms + 100),
            outcome="error",
            labels={"route": "/items"},
            exemplar={"user_id": f"u-{ms}"},
        )
    await worker_a.flush()
    await worker_b.flush()

    now: datetime = datetime.now(UTC)
    summary: LatencySummary = await worker_a.summarize(
        "http.request",
        start=now - timedelta(minutes=5),
        end=now + timedelta(minutes=1),
        labels={"route": "/items"},
    )
    print(summary.count, summary.errors, summary.min_ms, summary.max_ms)  # 200 100 1.0 200.0
    print(summary.p50_ms, summary.p95_ms, summary.p99_ms)  # 100.0 190.0 198.0
    print(summary.max_exemplar)  # {'user_id': 'u-100'}


asyncio.run(main())
```

* Cada store tem o próprio buffer, como dois processos. O `flush` de cada um
  soma no **mesmo** hash do Redis.
* `outcome` diferente de `"ok"` conta em `errors`.
* `min_ms` e `max_ms` são exatos, e o exemplar acompanha o máximo. Os
  percentis são [estimados](#precisao-dos-percentis).
* `labels` filtra: entra toda série que tem **todos** os pares passados. Sem
  `labels`, entram todas as séries da chave.
* `series(...)` recebe o mesmo intervalo e devolve um `LatencyPoint` por passo
  (`step_seconds`), para um gráfico.

Num serviço, ligue o flush periódico com `store.start()` e encerre com
`await store.stop()`, que descarrega o buffer uma última vez. O
`PerformanceMetrics(store=store, monitors=[...])` faz isso junto com outros
coletores, na ordem certa, por `async with`.

## Faixas por família

Use `buckets_ms` para dar a cada tipo de medição as próprias faixas. A família
é a parte da chave antes do primeiro ponto; uma chave inteira vence a família
dela, e o resto usa `default_buckets_ms` (5 ms a 10 s).

```python
from fakeredis import FakeAsyncRedis

from tempest_common.metrics import RedisLatencyStore

store: RedisLatencyStore = RedisLatencyStore(
    FakeAsyncRedis(),
    buckets_ms={
        "http": (25, 50, 100, 250, 500, 1000, 2500, 5000, 10000),
        "http.export": (1000, 5000, 30000, 120000),
    },
)
print(store.bounds_for("http.request")[-1])  # 10000.0
print(store.bounds_for("http.export")[-1])  # 120000.0
print(store.bounds_for("llm.chat")[-1])  # 10000.0
```

Toda chave ganha uma faixa aberta `+Inf` acima do maior limite. Ponha o maior
limite **acima do timeout** da operação, para o p99 não cair nela.

## Precisão dos percentis

O percentil é interpolado dentro da faixa em que o rank cai, com os limites
presos ao mínimo e ao máximo observados. O erro é no máximo a largura da
faixa; na faixa `+Inf`, só o máximo limita a estimativa. A função é pura:

```python
from tempest_common.metrics import estimate_percentile

buckets: list[tuple[float, int]] = [(10.0, 50), (20.0, 50)]
print(estimate_percentile(buckets, 0.5, min_ms=1.0, max_ms=20.0))  # 10.0
print(estimate_percentile(buckets, 0.99, min_ms=1.0, max_ms=20.0))  # 19.8
```

## Listar o que existe, e gauges

Use `keys(prefix)` e `gauges(key)` quando a página não sabe os nomes de
antemão. Com `gauge_history_s`, cada `flush` guarda também uma amostra do gauge,
lida por `gauge_history`.

```python
import asyncio

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import RedisLatencyStore


class Clock:
    """Um relógio que o exemplo avança à mão."""

    def __init__(self) -> None:
        self.now: float = 1_767_268_800.0

    def __call__(self) -> float:
        """Devolve o instante atual em segundos da época."""
        return self.now


async def main() -> None:
    clock: Clock = Clock()
    store: RedisLatencyStore = RedisLatencyStore(
        FakeAsyncRedis(), clock=clock, gauge_stale_after_s=60, gauge_history_s=1800
    )
    store.record("dep.redis", 2.0)
    store.record("tasks.send_email", 120.0)
    store.set_gauge("process.rss_bytes", 150e6, labels={"pid": "101"})
    for backlog in [0.0, 12.0]:
        store.set_gauge("queue.backlog", backlog)
        await store.flush()
        clock.now += 40

    print(await store.keys("dep."))  # ['dep.redis']
    print(await store.gauge_keys())  # ['process.rss_bytes', 'queue.backlog']
    print(await store.gauges("process.rss_bytes"))  # []
    history = await store.gauge_history("queue.backlog")
    print([(sample.at.second, sample.value) for sample in history])  # [(0, 0.0), (40, 12.0)]


asyncio.run(main())
```

* O `pid` 101 foi gravado há 80 s, acima dos 60 de `gauge_stale_after_s`, então
  a leitura o deixa de fora. Rótulo que muda a cada processo pede esse limite:
  o TTL vale para o hash inteiro do gauge, e quem está vivo o renova.
* O histórico guarda no máximo **uma amostra por `flush`** por série, até
  `gauge_history_max_samples` (padrão 720).

## Consolidar janelas fechadas

Use `closed_windows` e `delete_windows` quando um job copia as janelas para
outro lugar (uma tabela) e depois as remove do Redis.

```python
import asyncio
from datetime import UTC, datetime

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import RedisLatencyStore


async def main() -> None:
    clock_now: float = datetime(2026, 1, 1, 12, 0, 5, tzinfo=UTC).timestamp()
    store: RedisLatencyStore = RedisLatencyStore(FakeAsyncRedis(), clock=lambda: clock_now)
    store.record("http.request", 12.0, labels={"route": "/items"})
    await store.flush()
    before: datetime = datetime(2026, 1, 1, 13, tzinfo=UTC)
    for window in await store.closed_windows(before=before):
        print(window.key, window.start.isoformat(), window.count)  # http.request 2026-01-01T12:00:00+00:00 1
        print(await store.delete_windows([window]))  # 1
    print(await store.closed_windows(before=before))  # []


asyncio.run(main())
```

* `delete_windows` remove **exatamente o que foi lido**: o que um flush
  atrasado somou depois da leitura fica para a próxima.
* Para consolidar **sem** esvaziar o store, use `unrolled_windows` e
  `mark_rolled`. A janela continua legível e a próxima leitura devolve só o que
  chegou depois da marca.
* `summarize_windows(windows)` faz a mesma fusão sobre janelas que você guardou
  noutro lugar, e `summarize_steps(windows, 3600)` devolve um `LatencyPoint` por
  hora. `canonical_labels_hash(labels)` é a chave estável da série numa tabela.

## Quando o Redis falha

`record` nunca fala com o Redis, então um Redis fora do ar não atrasa o
trecho medido. Um `flush` que falha é logado em `tempest.metrics`, e as janelas
não enviadas voltam para o buffer, que guarda até `max_buffered_series` (10 000)
e conta o que descartou em `store.dropped_series`. Uma falha **depois** que o
script rodou (timeout na resposta) pode contar aquela janela duas vezes.

As leituras tocam várias chaves, então o store mira um Redis standalone (ou um
slot só de cluster, com uma `{hash tag}` no `prefix`).

!!! info "No `tempest-fastapi-sdk`"
    O SDK acrescenta o `LatencyMiddleware` (uma série por rota), a rota
    `/latency` com o relatório e o `LatencyRollup`, que consolida as janelas
    numa tabela do SQLAlchemy.

## Recapitulando

- `record` acumula, `flush` soma no Redis por Lua atômico, `summarize` e
  `series` leem.
- `buckets_ms` dá faixas por família; o erro de um percentil é no máximo a
  largura da faixa.
- `keys` e `gauges` listam o que existe; `gauge_history_s` guarda o histórico
  curto de um gauge.
- `closed_windows` + `delete_windows` consolidam noutro lugar;
  `unrolled_windows` + `mark_rolled`, mantendo as janelas no Redis.
