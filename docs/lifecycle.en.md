---
description: "ModelLifecycle: load an in-memory model once, even across threads, and release it without killing a call in flight."
---

# Model lifecycle

A large model (neural network weights, an index) is expensive to load. Two
things go wrong when each class handles that on its own:

- **Cold-start stampede:** three requests arrive together, all three see
  "not loaded" and all three load.
- **Unload under a running call:** the idle clock only moves when a call
  finishes, so a long call looks idle.

`ModelLifecycle` solves both in one place.

## Complete example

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

## Rules

- `use()` registers the call, loads if needed and, on exit, runs an unload
  that was waiting.
- `unload()` during a call returns `False` and stays pending; the model
  leaves when the last call finishes.
- `unload_if_idle(seconds)` never defers: with a call in flight, `False`.
- `build`, `release` and `is_loaded` belong to the owner — the lifecycle
  only decides **when** to call them.

## Recap

- Wrap every use of the model in `with lifecycle.use():`.
- `load()`, `unload()` and `unload_if_idle()` are thread-safe.
