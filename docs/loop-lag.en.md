---
description: "Use to find what blocks the event loop; covers LoopLagMonitor, the stack captured by a watchdog thread and sending the lag to a MetricSink."
---

# Event loop lag

A synchronous call inside `async` code (a heavy parse, a `bcrypt` without
`to_thread`) stalls every coroutine of the process at once. Per-operation
latency does not point at the culprit, because everything slows down together.

`LoopLagMonitor` measures how late the event loop runs and, when a block passes
the limit, logs the stack of the loop thread captured **while** it is still
blocked. It is part of the base install, no extra needed.

## Complete example

```python
import asyncio
import logging
import time

from tempest_common.metrics import LoopLagMonitor, RecordingSink


class Capture(logging.Handler):
    """Keep the monitor's warnings."""

    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Keep the formatted message."""
        self.messages.append(record.getMessage())


capture: Capture = Capture()
logger: logging.Logger = logging.getLogger("app.loop_lag")
logger.addHandler(capture)
logger.propagate = False


def parse_heavy_payload() -> None:
    """Block the loop thread: the defect we want to find."""
    time.sleep(0.4)


async def main() -> None:
    sink: RecordingSink = RecordingSink()
    async with LoopLagMonitor(
        interval_s=0.05,
        sink=sink,
        block_threshold_ms=100,
        labels={"component": "worker"},
        logger=logger,
    ):
        await asyncio.sleep(0.12)
        parse_heavy_payload()
        await asyncio.sleep(0.12)
    print(sink.records[0].key)  # loop.lag
    print(max(record.duration_ms for record in sink.records) > 200)  # True
    print("parse_heavy_payload" in capture.messages[0])  # True


asyncio.run(main())
```

## How it works

* A task runs `await asyncio.sleep(interval_s)` in a loop and sends
  `max(0.0, loop.time() - expected) * 1000` to `sink.record(key, ...)`.
* A daemon thread (only when `block_threshold_ms` is not `None`) sleeps until
  the probe's deadline plus the limit. If the probe did not advance, it
  captures `sys._current_frames()` of the loop thread and emits **one**
  `WARNING` per blocked cycle. The top of the stack goes as
  `exemplar={"frame": ...}` on the next measurement.

This avoids `loop.set_debug(True)` and `slow_callback_duration`, which
instrument every callback even when the loop is healthy.

## Parameters

| Parameter | Default | What it does |
| --- | --- | --- |
| `interval_s` | `0.5` | Time between measurements, in seconds (`> 0`). |
| `sink` | `None` | [`MetricSink`](metrics.md) that receives the lag in milliseconds. |
| `block_threshold_ms` | `100` | Lag that triggers the stack capture. `None` turns the thread off. |
| `key` | `"loop.lag"` | Key sent to the sink. |
| `labels` | `None` | Low-cardinality labels (`component`, `pid`). |
| `logger` | `tempest.loop_lag` | Logger that receives the warning. |

Outside an `async with`, use `start()` and `await stop()`. Both can be called
more than once. A sink that raises is logged on `tempest.metrics`, and the
monitor keeps measuring.

## Recap

- `LoopLagMonitor` measures the lag with one task and sends it to a
  `MetricSink`.
- With `block_threshold_ms`, a thread captures the stack of what blocked, once
  per cycle.
- Run one per process: each worker has its own event loop.
