---
description: "Use to measure blocks and external dependencies into one destination; covers MetricSink, FanOutSink, RecordingSink, PrometheusSink, DependencyMetrics and writing your own sink."
---

# Metrics

You want to see the duration of a block, of a job and of a call to an external
provider in the same place. Without a common destination every timer talks to
its own, and the block in the middle of a function becomes a hand-written
`time.perf_counter()`.

`MetricSink` is that common destination. Every timer in
`tempest_common.metrics` accepts one, and you swap the backend (Prometheus,
Redis, memory) without touching the measured code.

!!! info "Installation"
    `timed`, `MetricSink`, `FanOutSink`, `RecordingSink`, `DependencyMetrics`
    and `RedisLatencyStore` work with the base install. `PrometheusSink` needs
    `uv add "tempest-common[prometheus]"`, and reading the machine needs
    [`[metrics]`](host-metrics.md).

## Measure a block

Use `with timed(...)` or `async with timed(...)` with `sink=` when you want the
duration of a block in the destination.

```python
import asyncio

from tempest_common.metrics import RecordingSink, timed

sink: RecordingSink = RecordingSink()


async def ask_llm(model: str, prompt: str) -> str:
    """Pretend to call an external provider."""
    async with timed("llm", op="chat", sink=sink, labels={"model": model}):
        await asyncio.sleep(0.01)
        return f"answer to {prompt!r}"


def render_report(rows: int) -> str:
    """A sync block measured in the middle of a larger function."""
    with timed("report", op="render", sink=sink):
        body: str = "\n".join(f"line {i}" for i in range(rows))
    return body


async def main() -> None:
    await ask_llm("gpt-x", "hi")
    render_report(3)
    first, second = sink.records
    print(first.key, first.outcome, first.labels)  # llm.chat ok {'model': 'gpt-x'}
    print(second.key, second.outcome, second.labels)  # report.render ok {}


asyncio.run(main())
```

* The key is `"<layer>.<op>"`. The part before the first dot is the **family**,
  which groups related keys.
* `labels` reaches the sink as it is. Use low-cardinality values only (model,
  provider), never a per-request id.
* `exemplar=` carries free attributes of this measurement (the request id) for
  a sink that keeps a sample of the worst call. A value that only exists inside
  the block goes in through `as`: `timer.exemplar["response_id"] = "r-1"`.
* `RecordingSink` keeps everything in memory: it is for tests.

The decorator, the log record of each call and the per-layer totals are in
[Time per layer](timing.md).

## How it ended: the `outcome`

Use the `outcome` to tell an error from a timeout. The sink receives one of the
four values of `MetricOutcomeEnum`:

| `outcome` | When |
| --- | --- |
| `ok` | The block ended without an exception. |
| `error` | Any other exception. |
| `timeout` | An exception whose class, or a base of it, has `Timeout` in the name: `TimeoutError`, `httpx.ReadTimeout`, the `APITimeoutError` of OpenAI-style clients. |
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

In the second case the deadline is **outside** the `timed` block, so what
reaches the block is the cancellation. To count it as `timeout`, put `timed`
outside the deadline.

## Prometheus

Use `PrometheusSink` when an endpoint of yours already serves a
`prometheus-client` registry. Each key becomes a histogram in seconds,
`<namespace>_<key>_duration_seconds`, with the `outcome` label plus the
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

* **`registry` is required.** Pass the one your endpoint serves, so the series
  never lands on a registry nobody scrapes.
* **The key becomes a name.** Every run of characters outside `[a-zA-Z0-9_]`
  becomes one `_` (`metric_name_for`). Two keys that give the same name
  (`llm.chat` and `llm-chat`) raise `ValueError` on the second.
* **Buckets per key.** `buckets=` applies to every key; `key_buckets` gives one
  key its own. The default is the one of `prometheus-client` (5 ms to 10 s).
* **Fixed labels per key.** A call with other label names raises `ValueError`.
  `timed` catches it, logs it on `tempest.metrics` and goes on: your code sees
  nothing.
* **`outcome` is reserved** as a label name.

`FanOutSink(a, b)` sends each call to several sinks, in order. A sink that
raises is logged, and the next ones still receive the call.

## External dependencies: `DependencyMetrics`

Use `DependencyMetrics` to get latency, status and timeouts **per
dependency**. `transport("name")` is an `httpx` transport;
`track("name", op="...")` measures a block, for what is not `httpx`.

```python
import asyncio
import time

import httpx

from tempest_common.metrics import DependencyMetrics, RecordingSink

sink: RecordingSink = RecordingSink()
deps: DependencyMetrics = DependencyMetrics(sink)


def fake_gateway(request: httpx.Request) -> httpx.Response:
    """Pretend gateway: 200 for a charge, a timeout for a refund."""
    if request.url.path.startswith("/refunds"):
        raise httpx.ReadTimeout("no response", request=request)
    return httpx.Response(200, json={"id": "ch_1"}, request=request)


def send_email_blocking(to: str) -> None:
    """Pretend to be a sync SMTP client."""
    time.sleep(0.01)


async def main() -> None:
    transport: httpx.AsyncBaseTransport = deps.transport(
        "payments", inner=httpx.MockTransport(fake_gateway)
    )
    async with httpx.AsyncClient(
        base_url="https://api.gateway.test", transport=transport
    ) as client:
        await client.post("/charges/123?token=secret")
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

It prints:

```text
dep.payments ok [('host', 'api.gateway.test'), ('method', 'POST'), ('status_class', '2xx')]
dep.payments timeout [('host', 'api.gateway.test'), ('method', 'POST'), ('status_class', 'none')]
dep.smtp ok [('op', 'send')]
```

* **The key is `"dep.<name>"`**, with the logical name you gave. Path and query
  go nowhere. The name accepts letters, digits, `_` and `-`; a URL raises
  `ValueError`.
* **Being a transport, not an event hook,** it also counts the timeout and the
  refused connection, which have no response.
* **The `outcome`** is `error` for a `5xx` response. A `4xx` is the dependency
  answering, so it is recorded as `ok` with `status_class="4xx"`.
* **One name, one kind.** The same name in `transport` and in `track` raises
  `ValueError`, because the labels differ.
* **The duration runs up to the response headers** (or up to the exception).
* The time also goes to the `"dep"` layer of the
  [per-layer accumulator](timing.md#add-up-the-time-per-layer). With
  `per_name_layer=True` it goes to `"dep.<name>"` too, to say which dependency
  held the work.

The transport also fits the `HTTPClient` of this package, through
`HTTPClient(transport=deps.transport("payments"))`: each retry attempt is one
measurement. With a custom transport `httpx` does not apply `verify_tls`,
`limits` or `http2`; those options go in `inner`. For a sync `httpx.Client`,
use `deps.sync_transport("geocoder")`.

## Write your own sink

Use your own sink when the destination is none of the ready-made ones. The
contract is a `Protocol` with two **synchronous** methods that **do no I/O**:
they run inside the measured block. Buffer in memory and flush from a loop of
yours.

```python
import asyncio
from collections.abc import Mapping

from pydantic import JsonValue

from tempest_common.metrics import MetricSink, timed


class BufferedSink:
    """Buffers in memory; a loop of its own flushes the buffer."""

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
        """Only store: no I/O on the measured path."""
        self.buffer.append((key, duration_ms, outcome))

    def set_gauge(
        self,
        key: str,
        value: float,
        /,
        *,
        labels: Mapping[str, str] | None = None,
    ) -> None:
        """This sink ignores gauges."""

    async def flush(self) -> int:
        """Flush the buffer (here, just count it) and empty it."""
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

The required parameters are positional-only (`/`), so you name them as you
like; the optional ones are keyword-only and part of the contract by name.

!!! info "In `tempest-fastapi-sdk`"
    The SDK adds what depends on FastAPI and SQLAlchemy: the latency and
    access-log middlewares, the `/metrics` and `/latency` routes, `PoolMetrics`
    and `LatencyRollup` (history in the database). All of them write to a
    `MetricSink`.

## Recap

- `timed(..., sink=...)` sends the duration to a `MetricSink`, with the key
  `"<layer>.<op>"`, `labels`, `exemplar` and an `outcome` that tells `error`,
  `timeout` and `cancelled` apart.
- `PrometheusSink(registry)` writes histograms; `FanOutSink` sends to several
  destinations; `RecordingSink` is for tests.
- `DependencyMetrics` measures dependencies by logical name: `transport(...)`
  for `httpx`, `track(...)` for the rest.
- Next: [Latency in Redis](latency-store.md), [Time per layer](timing.md),
  [Host metrics](host-metrics.md), [Product metrics](product-metrics.md) and [Event loop lag](loop-lag.md).
