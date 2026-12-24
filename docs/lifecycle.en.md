---
description: "ModelLifecycle for thread-safe in-memory models and AsyncResourceLifecycle for async resources managed with async with."
---

# Lifecycle

This subpackage provides two framework-free contracts:

- `ModelLifecycle`: load an in-memory model once across threads and
  release it safely.
- `AsyncResourceLifecycle`: async contract (`is_connected`, `connect()`,
  `disconnect()`, `lifespan()` and `async with`) for process-wide
  resources such as Redis clients or database pools.

## `ModelLifecycle` example

A large model (neural network weights, an index) is expensive to load. Two
things go wrong when each class handles that on its own:

- **Cold-start stampede:** three requests arrive together, all three see
  "not loaded" and all three load.
- **Unload under a running call:** the idle clock only moves when a call
  finishes, so a long call looks idle.

`ModelLifecycle` solves both in one place.

```python
import threading

from tempest_common.lifecycle import ModelLifecycle


class Translator:
    def __init__(self) -> None:
        self.model: dict[str, str] | None = None
        self.builds: int = 0
        self.lifecycle: ModelLifecycle = ModelLifecycle(
            build=self._build,
            release=self._release,
            is_loaded=lambda: self.model is not None,
        )

    def _build(self) -> None:
        self.builds += 1
        self.model = {"hello": "olá"}

    def _release(self) -> None:
        self.model = None

    def translate(self, word: str) -> str:
        with self.lifecycle.use():
            assert self.model is not None
            return self.model.get(word, word)


translator: Translator = Translator()
threads: list[threading.Thread] = [
    threading.Thread(target=translator.translate, args=("hello",)) for _ in range(8)
]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(translator.builds)  # 1
print(translator.lifecycle.unload())  # True
print(translator.model)  # None
```

Eight threads called `translate` at once and the model was built **once**.

## `AsyncResourceLifecycle` example

```python
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from tempest_common.lifecycle import AsyncResourceLifecycle


class Pool(AsyncResourceLifecycle[dict[str, bool]]):
    def __init__(self) -> None:
        self._conn: dict[str, bool] | None = None

    @property
    def is_connected(self) -> bool:
        return self._conn is not None

    async def connect(self) -> None:
        if self._conn is None:
            self._conn = {"open": True}

    async def disconnect(self) -> None:
        self._conn = None

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[dict[str, bool]]:
        await self.connect()
        try:
            assert self._conn is not None
            yield self._conn
        finally:
            await self.disconnect()


async def main() -> None:
    pool: Pool = Pool()
    print(pool.is_connected)  # False
    async with pool as conn:
        print(pool.is_connected)  # True
        print(conn)  # {'open': True}
    print(pool.is_connected)  # False


asyncio.run(main())
```

!!! info "In `tempest-fastapi-sdk`"
    The SDK's `LifespanDependencyMixin` adds only FastAPI's
    `lifespan_dependency` (`Depends(..., scope="lifespan")`) adapter.

## Rules

- `use()` registers the call, loads if needed and, on exit, runs an unload
  that was waiting.
- `unload()` during a call returns `False` and stays pending; the model
  leaves when the last call finishes.
- `unload_if_idle(seconds)` never defers: with a call in flight, `False`.
- `build`, `release` and `is_loaded` belong to the owner — `ModelLifecycle`
  only decides **when** to call them.
- In `AsyncResourceLifecycle`, each `async with` entry is tracked per
  instance and per `asyncio.Task`, so nested and concurrent entries exit
  the matching context without global state.

!!! tip "One-off or periodic task"
    `spawn_background` and `run_periodically`, from the same subpackage, have
    their own page: [Background tasks](background.md).

## Recap

- Wrap every use of the model in `with lifecycle.use():`.
- `load()`, `unload()` and `unload_if_idle()` are thread-safe.
- Subclasses of `AsyncResourceLifecycle` implement `is_connected`,
  `connect()`, `disconnect()` and `lifespan()`, and gain `async with` for
  free.
