---
description: "Use to read CPU, memory, disk, GPU, your own process and Redis, once or on a timer; covers MetricsUtils, HostResourceProbe, ProcessResourceProbe and RedisInfoProbe."
---

# Host metrics

You want to answer "how is this machine right now?" on a diagnostics page, or
draw the CPU and memory series over the day. `MetricsUtils` reads once; the
probes read on a timer and publish to a [`MetricSink`](metrics.md).

```bash
uv add "tempest-common[metrics]"
```

The extra brings `psutil` and `nvidia-ml-py`. Without it,
`import tempest_common.metrics` works, and the first `MetricsUtils.cpu()` raises
`ImportError` naming the extra. `RedisInfoProbe` does not need it.

## A snapshot of the machine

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

The collectors also exist one by one: `cpu(interval=...)`, `memory()`,
`disk(path)`, `disks(paths)`, `gpus()` and `process(pid)`, each with an
`*_async` variant. The GPU list is empty when there is no NVIDIA driver.

!!! warning "`MetricsUtils.cpu(interval=...)` blocks the event loop"
    The sync call spends `interval` seconds sampling. In `async` code, use
    `cpu_async` or `snapshot_async`, which run in a thread.

!!! warning "One disk: use `disk_async`, not `disks_async([path])`"
    `disk_async("/mnt/gone")` raises `FileNotFoundError`.
    `disks_async(["/mnt/gone"])` logs and returns `[]`: on a dashboard the
    failure becomes "no disk". For several paths with visible errors, pass
    `strict=True`.

## One process

```python
from tempest_common.metrics import MetricsUtils, ProcessMetrics

MetricsUtils.process()
reading: ProcessMetrics = MetricsUtils.process()
print(reading.rss_bytes > 0, reading.num_threads >= 1)  # True True
```

`cpu_percent` is the usage since the previous reading of the same PID, so the
first one returns `0.0`. It is per core, as in `top`: it passes 100 with several
cores busy.

## Periodic probes

| Probe | Gauges | Default interval |
| --- | --- | --- |
| `HostResourceProbe` | `host.cpu_percent`, `host.memory_percent`, `host.disk_percent` | 60 s |
| `ProcessResourceProbe` | `process.cpu_percent`, `process.rss_bytes` (`pid` label) | 30 s |
| `RedisInfoProbe` | `redis.used_memory_bytes`, `redis.connected_clients` | 30 s |

```python
import asyncio
from collections.abc import Mapping

from tempest_common.metrics import ProcessResourceProbe, RecordingSink, RedisInfoProbe


class FakeRedis:
    """Answers INFO like redis.asyncio.Redis."""

    async def info(self, section: str, /) -> Mapping[str, object]:
        """Return the fields of the requested section."""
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

* `start()` and `await stop()` can be called more than once.
* `HostResourceProbe` and `ProcessResourceProbe` wait one interval before the
  first reading, because CPU is measured between two readings.
  `RedisInfoProbe` reads as soon as it starts.
* `fields=(RedisInfoFieldEnum.MAXMEMORY, ...)` picks other `INFO` fields.
* A reading that fails becomes a log line, and the next round goes on.
  `RedisInfoProbe` logs only the error class, without the URL or the password.

### History: `history=True`

A gauge keeps only the current value. With `history=True` the probe also passes
each reading to `sink.record()`, and [`RedisLatencyStore`](latency-store.md)
aggregates it per window. The value goes in unconverted: `mean_ms` and `max_ms`
are in the gauge's unit, despite the suffix. Set `buckets_ms` for those keys
before using a percentile of them.

Do not use `history=True` with `PrometheusSink`: it divides what `record`
receives by 1000, and the Prometheus server already keeps the gauge history.

!!! warning "In a container, `host.*` is the whole machine"
    `psutil` reads `/proc`, which does not know the cgroup limit. For what your
    service consumes, use `ProcessResourceProbe`.

## Recap

- `MetricsUtils` reads CPU, memory, disk, GPU and process on demand; in `async`
  code, use the `*_async` variants.
- The probes publish gauges to a `MetricSink`; with `history=True`, the history
  too.
- Run `ProcessResourceProbe` in every process; the `pid` label keeps the series
  apart.
