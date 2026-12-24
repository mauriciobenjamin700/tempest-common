---
description: "Use to get p50, p95, p99 and the worst case across processes, without Prometheus; covers RedisLatencyStore, buckets per family, gauges with history and consolidating windows."
---

# Latency in Redis

You want p50, p95, p99, the maximum and the worst case of each operation per
time window. Your service runs several processes, and you have no Prometheus
with PromQL to query.

`RedisLatencyStore` is a [`MetricSink`](metrics.md) that merges every process
into one histogram per window, in the Redis you probably already run.

!!! info "Installation"
    The store takes a ready client (`redis.asyncio.Redis`) and only calls
    `eval`. This package does not import `redis`: install the client your
    project uses. In tests, `uv add --dev "fakeredis[lua]"` runs the Lua
    scripts.

## Write and read

`record` only buffers in memory, no I/O; `flush` ships the buffer to Redis;
`summarize` reads a range.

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

* Each store has its own buffer, like two processes. Each `flush` adds to the
  **same** Redis hash.
* An `outcome` other than `"ok"` counts in `errors`.
* `min_ms` and `max_ms` are exact, and the exemplar follows the maximum. The
  percentiles are [estimates](#percentile-accuracy).
* `labels` filters: every series carrying **all** the given pairs is included.
  Without `labels`, every series of the key is.
* `series(...)` takes the same range and returns one `LatencyPoint` per step
  (`step_seconds`), for a chart.

In a service, turn the periodic flush on with `store.start()` and finish with
`await store.stop()`, which flushes the buffer one last time.
`PerformanceMetrics(store=store, monitors=[...])` does it together with other
collectors, in the right order, through `async with`.

## Buckets per family

Use `buckets_ms` to give each kind of measurement its own bounds. The family is
the part of the key before the first dot; a full key wins over its family, and
the rest uses `default_buckets_ms` (5 ms to 10 s).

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

Every key gets an open `+Inf` band above the highest bound. Put the highest
bound **above the operation's timeout**, so the p99 does not land in it.

## Percentile accuracy

A percentile is interpolated inside the band its rank falls in, with the bounds
clamped to the observed minimum and maximum. The error is at most the width of
the band; in the `+Inf` band only the maximum bounds the estimate. The function
is pure:

```python
from tempest_common.metrics import estimate_percentile

buckets: list[tuple[float, int]] = [(10.0, 50), (20.0, 50)]
print(estimate_percentile(buckets, 0.5, min_ms=1.0, max_ms=20.0))  # 10.0
print(estimate_percentile(buckets, 0.99, min_ms=1.0, max_ms=20.0))  # 19.8
```

## List what exists, and gauges

Use `keys(prefix)` and `gauges(key)` when the page does not know the names in
advance. With `gauge_history_s`, each `flush` also keeps a sample of the gauge,
read by `gauge_history`.

```python
import asyncio

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import RedisLatencyStore


class Clock:
    """A clock the example moves by hand."""

    def __init__(self) -> None:
        self.now: float = 1_767_268_800.0

    def __call__(self) -> float:
        """Return the current instant in epoch seconds."""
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

* `pid` 101 was written 80 s ago, above the 60 of `gauge_stale_after_s`, so the
  read leaves it out. A label that changes with every process needs that limit:
  the TTL applies to the gauge's whole hash, and whoever is alive renews it.
* The history keeps at most **one sample per `flush`** per series, up to
  `gauge_history_max_samples` (720 by default).

## Consolidate closed windows

Use `closed_windows` and `delete_windows` when a job copies the windows
elsewhere (a table) and then removes them from Redis.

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

* `delete_windows` removes **exactly what was read**: what a late flush added
  after the read stays for the next one.
* To consolidate **without** emptying the store, use `unrolled_windows` and
  `mark_rolled`. The window stays readable and the next read returns only what
  arrived after the mark.
* `summarize_windows(windows)` does the same merge over windows you kept
  somewhere else, and `summarize_steps(windows, 3600)` returns one
  `LatencyPoint` per hour. `canonical_labels_hash(labels)` is the series' stable
  key in a table.

## When Redis fails

`record` never talks to Redis, so a Redis that is down does not slow the
measured block. A `flush` that fails is logged on `tempest.metrics`, and the
unsent windows go back to the buffer, which holds up to `max_buffered_series`
(10,000) and counts what it dropped in `store.dropped_series`. A failure
**after** the script ran (a timeout on the reply) can count that window twice.

Reads touch several keys, so the store targets a standalone Redis (or a single
cluster slot, with a `{hash tag}` in `prefix`).

!!! info "In `tempest-fastapi-sdk`"
    The SDK adds `LatencyMiddleware` (one series per route), the `/latency`
    route with the report and `LatencyRollup`, which consolidates the windows
    into a SQLAlchemy table.

## Recap

- `record` buffers, `flush` adds to Redis with atomic Lua, `summarize` and
  `series` read.
- `buckets_ms` gives bounds per family; a percentile's error is at most the
  width of the band.
- `keys` and `gauges` list what exists; `gauge_history_s` keeps a gauge's short
  history.
- `closed_windows` + `delete_windows` consolidate elsewhere;
  `unrolled_windows` + `mark_rolled` do it while keeping the windows in Redis.
