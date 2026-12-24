---
description: "configure_logging, configure_root_once, JSONFormatter and LogUtils: JSON logs with the request id, one rotating file per level and optional redaction."
---

# Logging

`tempest_common.logging` writes structured logs: one JSON line per record,
with the [request id](context.md) of the request in flight and the `extra`
fields at the top level of the object.

## Configure a logger

`configure_logging` installs a JSON handler on stdout and, with `log_dir`,
one file per level (`debug.log` ... `critical.log`) plus `500.log`, all
rotating by size (10 MB, 5 backups).

```python
import json
import tempfile
from pathlib import Path

from tempest_common.context import clear_request_id, set_request_id
from tempest_common.logging import configure_logging

with tempfile.TemporaryDirectory() as tmp:
    logger = configure_logging(
        "INFO",
        logger_name="billing",
        log_dir=tmp,
        stdout=False,
        redact=True,
    )
    token = set_request_id("req-42")
    try:
        logger.info("charge for ana@example.com", extra={"amount": 100})
    finally:
        clear_request_id(token)

    print(sorted(path.name for path in Path(tmp).iterdir()))  # ['500.log', 'critical.log', 'debug.log', 'error.log', 'info.log', 'warning.log']
    line = json.loads((Path(tmp) / "info.log").read_text().splitlines()[0])
    print(line["message"], line["request_id"], line["amount"])  # charge for [REDACTED] req-42 100

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
```

Each file receives **only** its own level: an `ERROR` never shows up in
`warning.log`. `redact=True` hangs a [`RedactionFilter`](redaction.md) on
every handler; pass a `RedactionPolicy` to add your domain's keys.

!!! tip "Time-based rotation"
    `rotate_when="midnight"` (or `"H"`, `"D"`, `"W0"`...) swaps size-based
    rotation for time-based; `max_bytes=0` turns rotation off for a host
    whose `logrotate` already owns it.

## The root logger, once

Calling `configure_logging` in every module gives each its own handler set,
all opening the **same** six files. `configure_root_once` configures the
root logger on the first call and ignores the next ones; module loggers just
propagate into it.

```python
import logging

from tempest_common.logging import configure_root_once

root = configure_root_once(level="INFO", file_output=False)
again = configure_root_once(level="DEBUG")

print(root is again, logging.getLevelName(root.level))  # True INFO
```

In a Django project, call it from your app's `AppConfig.ready()`.
`reinitialize_logging()` re-enables the loggers that
`logging.config.fileConfig` (the one in Alembic's `env.py`, for example)
disables and clears the latch, so the next `configure_root_once` installs
the handlers again.

## `LogUtils`

`LogUtils` configures and keeps a logger, and takes fields as keywords:

```python
import json
import tempfile
from pathlib import Path

from tempest_common.logging import LogUtils

with tempfile.TemporaryDirectory() as tmp:
    log = LogUtils("orders", log_dir=tmp, stdout=False, scope="logger")
    log.info("order created", order_id=7)

    line = json.loads((Path(tmp) / "info.log").read_text().splitlines()[0])
    print(line["logger"], line["message"], line["order_id"])  # orders order created 7

    for handler in list(log.logger.handlers):
        log.logger.removeHandler(handler)
        handler.close()
```

`log.error_500(...)` writes an `ERROR` that also lands in `500.log`, the
file for grave failures.

Every level method takes `exc_info`: `True`, `"auto"` (only when an exception is
being handled) or **the exception**. That is how to write the traceback without
the data that caused it: see
[An exception without the refused value](redaction.md#an-exception-without-the-refused-value).

## Shared state

The `configure_root_once` latch is the module global `_root_configured` of
`tempest_common.logging.config`. It is process state: `tempest-fastapi-sdk`
re-exports these functions (`tempest_fastapi_sdk.core`,
`tempest_fastapi_sdk.utils.LogUtils`) and keeps no latch of its own.

## Recap

- `configure_logging`: JSON on stdout, one rotating file per level,
  optional `redact=`.
- `configure_root_once`: the root logger, once per process.
- `LogUtils`: fields as keywords, `error_500` for `500.log`.
