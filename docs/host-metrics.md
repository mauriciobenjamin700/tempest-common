---
description: "Use para ler CPU, memória, disco, GPU, o próprio processo e o Redis, uma vez ou num intervalo; contém MetricsUtils, HostResourceProbe, ProcessResourceProbe e RedisInfoProbe."
---

# Métricas do host

Você quer responder "como está esta máquina agora?" numa página de
diagnóstico, ou desenhar a série de CPU e memória ao longo do dia. O
`MetricsUtils` lê uma vez; as sondas leem num intervalo e publicam num
[`MetricSink`](metrics.md).

```bash
uv add "tempest-common[metrics]"
```

O extra traz `psutil` e `nvidia-ml-py`. Sem ele, `import tempest_common.metrics`
funciona, e o primeiro `MetricsUtils.cpu()` levanta `ImportError` com o nome do
extra. A `RedisInfoProbe` não precisa dele.

## Uma foto da máquina

```python
import asyncio

from tempest_common.metrics import MetricsUtils, SystemMetrics


async def main() -> None:
    snapshot: SystemMetrics = await MetricsUtils.snapshot_async(disk_paths=["/"])
    print(0 <= snapshot.memory.percent <= 100)  # True
    print([disk.path for disk in snapshot.disks])  # ['/']
    print(sorted(snapshot.to_dict()))  # ['cpu', 'disks', 'gpus', 'memory']


asyncio.run(main())
```

Os coletores também existem um a um: `cpu(interval=...)`, `memory()`,
`disk(path)`, `disks(paths)`, `gpus()` e `process(pid)`, cada um com a variante
`*_async`. A lista de GPUs vem vazia quando não há driver da NVIDIA.

!!! warning "`MetricsUtils.cpu(interval=...)` bloqueia o event loop"
    A chamada síncrona gasta `interval` segundos amostrando. Em código `async`,
    use `cpu_async` ou `snapshot_async`, que rodam em thread.

!!! warning "Um disco: use `disk_async`, não `disks_async([path])`"
    `disk_async("/mnt/sumiu")` levanta `FileNotFoundError`.
    `disks_async(["/mnt/sumiu"])` loga e devolve `[]`: num painel, a falha vira
    "sem disco". Para vários caminhos com erro à mostra, passe `strict=True`.

## Um processo

```python
from tempest_common.metrics import MetricsUtils, ProcessMetrics

MetricsUtils.process()
reading: ProcessMetrics = MetricsUtils.process()
print(reading.rss_bytes > 0, reading.num_threads >= 1)  # True True
```

`cpu_percent` é o uso desde a leitura anterior do mesmo PID, então a primeira
devolve `0.0`. É por núcleo, como no `top`: passa de 100 com vários núcleos
ocupados.

## Sondas periódicas

| Sonda | Gauges | Intervalo padrão |
| --- | --- | --- |
| `HostResourceProbe` | `host.cpu_percent`, `host.memory_percent`, `host.disk_percent` | 60 s |
| `ProcessResourceProbe` | `process.cpu_percent`, `process.rss_bytes` (rótulo `pid`) | 30 s |
| `RedisInfoProbe` | `redis.used_memory_bytes`, `redis.connected_clients` | 30 s |

```python
import asyncio
from collections.abc import Mapping

from tempest_common.metrics import ProcessResourceProbe, RecordingSink, RedisInfoProbe


class FakeRedis:
    """Responde o INFO como o redis.asyncio.Redis."""

    async def info(self, section: str, /) -> Mapping[str, object]:
        """Devolve os campos da seção pedida."""
        return {"used_memory": 1024, "connected_clients": 3}


async def main() -> None:
    sink: RecordingSink = RecordingSink()
    redis_probe: RedisInfoProbe = RedisInfoProbe(FakeRedis(), sink=sink)
    process_probe: ProcessResourceProbe = ProcessResourceProbe(
        sink=sink, interval_s=0.05, labels={"role": "api"}
    )
    redis_probe.start()
    process_probe.start()
    await asyncio.sleep(0.2)
    await process_probe.stop()
    await redis_probe.stop()
    print(sorted({gauge.key for gauge in sink.gauges}))  # ['process.cpu_percent', 'process.rss_bytes', 'redis.connected_clients', 'redis.used_memory_bytes']


asyncio.run(main())
```

* `start()` e `await stop()` podem ser chamados mais de uma vez.
* `HostResourceProbe` e `ProcessResourceProbe` esperam um intervalo antes da
  primeira leitura, porque a CPU é medida entre duas leituras. A
  `RedisInfoProbe` lê ao ligar.
* `fields=(RedisInfoFieldEnum.MAXMEMORY, ...)` escolhe outros campos do `INFO`.
* Uma leitura que falha vira uma linha de log, e a próxima rodada segue. A
  `RedisInfoProbe` loga só a classe do erro, sem URL nem senha.

### Histórico: `history=True`

Um gauge guarda só o valor atual. Com `history=True`, a sonda também passa cada
leitura a `sink.record()`, e o [`RedisLatencyStore`](latency-store.md) agrega
por janela. O valor entra sem conversão: `mean_ms` e `max_ms` ficam na unidade
do gauge, apesar do sufixo. Defina `buckets_ms` para essas chaves antes de usar
um percentil delas.

Não use `history=True` com o `PrometheusSink`: ele divide por 1000 o que o
`record` recebe, e o servidor Prometheus já guarda o histórico do gauge.

!!! warning "Em container, `host.*` é a máquina inteira"
    O `psutil` lê o `/proc`, que não conhece o limite do cgroup. Para o consumo
    do seu serviço, use a `ProcessResourceProbe`.

## Recapitulando

- `MetricsUtils` lê CPU, memória, disco, GPU e processo sob demanda; em código
  `async`, use as variantes `*_async`.
- As sondas publicam gauges num `MetricSink`; com `history=True`, também o
  histórico.
- Ligue a `ProcessResourceProbe` em cada processo; o rótulo `pid` separa as
  séries.
