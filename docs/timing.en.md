---
description: "Use to time a function, a block or a whole class; covers timed, instrument_layer, threshold_ms, OpenTelemetry spans and the per-layer accumulator."
---

# Time per layer

A slow job takes 480 ms and you only see the total. What is missing is whether
the time went to the business rule, the database or an external call. `timed`
measures a function or a block; `instrument_layer`, a whole class; and the
accumulator adds it all up per layer.

## Time a function with `@timed`

Use `@timed` for one operation, sync or async. Each call emits a structured log
record with `layer`, `op`, `duration_ms` and `outcome` (`"ok"` or `"error"`) on
the `tempest.timing` logger (`DEFAULT_TIMING_LOGGER`).

```python
import asyncio

from tempest_common.logging import configure_logging
from tempest_common.metrics import timed

configure_logging(level="INFO", file_output=False)


@timed("service", op="calculate_discount")
def calculate_discount(subtotal_cents: int, pct: float) -> int:
    """Compute the discount in cents."""
    return int(subtotal_cents * pct)


@timed("repository", op="fetch_order_items")
async def fetch_order_items(order_id: str) -> list[str]:
    """Fetch the items of an order."""
    await asyncio.sleep(0.01)
    return [f"{order_id}-item-1"]


async def main() -> None:
    print(calculate_discount(10_000, 0.1))  # 1000
    print(await fetch_order_items("ord-42"))  # ['ord-42-item-1']


asyncio.run(main())
```

The decorator keeps the function's type: `mypy` still sees `int` and
`list[str]`.

### Only the slow ones: `threshold_ms`

Use `threshold_ms` to log only the call that passes the limit. A call that
raises is **always** logged, at `error_level` (`ERROR` by default), even below
the limit.

```python
import logging

from tempest_common.metrics import timed


class Capture(logging.Handler):
    """Keep the emitted messages."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Keep the level and the operation."""
        self.seen.append(f"{record.levelname} {getattr(record, 'op', '')}")


capture: Capture = Capture()
logger: logging.Logger = logging.getLogger("tempest.timing")
logger.addHandler(capture)
logger.propagate = False
logger.setLevel(logging.INFO)


@timed("external", op="charge", threshold_ms=1000.0)
def charge(cents: int) -> int:
    """Refuse a negative amount."""
    if cents < 0:
        raise ValueError("negative amount")
    return cents


charge(100)
try:
    charge(-1)
except ValueError:
    pass
print(capture.seen)  # ['ERROR charge']
```

### A block

`timed` is also a sync and async context manager; that form requires `op`, and
entering the block without it raises `ValueError`. One instance times one block
at a time: entering it again before it exits raises `RuntimeError`, so build
one per block, as `with timed(...):` already does. With `sink=`, the
measurement also goes to a [metric destination](metrics.md).

## A whole class: `@instrument_layer`

Use `@instrument_layer` to time every public method without repeating `@timed`.

```python
import asyncio

from tempest_common.metrics import RecordingSink, instrument_layer

sink: RecordingSink = RecordingSink()


class BaseRepository:
    """A shared base."""

    async def get_by_id(self, item_id: int) -> str:
        """Fetch by id."""
        return f"item-{item_id}"


@instrument_layer("repository", sink=sink)
class ItemRepository(BaseRepository):
    """Inherits get_by_id and adds list."""

    async def list(self) -> list[str]:
        """List everything."""
        return []

    def to_response(self, item: str) -> str:
        """Sync: left out by default."""
        return item


async def main() -> None:
    repository: ItemRepository = ItemRepository()
    await repository.get_by_id(7)
    await repository.list()
    repository.to_response("x")
    print([record.key for record in sink.records])  # ['repository.ItemRepository.get_by_id', 'repository.ItemRepository.list']


asyncio.run(main())
```

* **An inherited method is recorded under the subclass name**, without changing
  the base.
* **Only `async def` by default.** `include_sync=True` adds the sync ones and
  `exclude=` skips names.
* **No double wrapping.** A method already decorated with `@timed` keeps its own
  configuration.
* `_private` methods, dunders, `@property` and generators are left alone;
  `@classmethod` and `@staticmethod` stay descriptors.

## Add up the time per layer

Use `start_layer_timings`, `get_layer_timings` and `clear_layer_timings` around
one unit of work (a job, a message) to learn how much was spent in each layer.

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
    """Pretend to run a query."""
    await asyncio.sleep(0.01)


@timed("service", op="sync_catalog")
async def sync_catalog() -> None:
    """Query twice."""
    await load()
    await load()


async def run_job() -> dict[str, float]:
    """Run the job inside a timing scope."""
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

Layers are **inclusive**: `service` contains the time of the `repository` it
called. The accumulator lives in a `ContextVar`, so concurrent tasks do not
mix. A call below `threshold_ms` produces no log line but still counts in the
sum. Outside a scope, `get_layer_timings()` returns `None`.

## OpenTelemetry

With the `opentelemetry` package installed, each call opens a
`"<layer>.<op>"` span with the `tempest.layer` and `tempest.op` attributes,
marked `ERROR` when it raises. The `JSONFormatter` of
[`tempest_common.logging`](logging.md) puts `trace_id` and `span_id` on the
line. Without the package no span is opened and the rest works the same. This
package has no extra for it: use the one your project already installs.

!!! info "In `tempest-fastapi-sdk`"
    `AccessLogMiddleware(include_layer_timings=True)` opens and closes the scope
    on every request and puts the `layers` summary on the access log line.

## Recap

- `@timed("service", op=..., threshold_ms=...)` times and logs a sync or async
  function; `with timed(...)` and `async with timed(...)` time a block.
- `@instrument_layer("repository")` times the class's public methods, inherited
  ones included, without changing the base.
- `start_layer_timings`/`get_layer_timings`/`clear_layer_timings` add up per
  layer; layers are inclusive.
- `sink=` takes each measurement to a [`MetricSink`](metrics.md).
