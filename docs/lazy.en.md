---
description: "load_lazy_attribute: the PEP 562 __getattr__ that lets an __init__ re-export names without importing heavy submodules too early."
---

# Lazy re-exports

An `__init__.py` that re-exports everything with `from .heavy import X as X`
pays for every submodule on `import package`, including the ones whose
optional dependency is not even installed. PEP 562's answer is a module-level
`__getattr__`: a name is imported only when someone reads it.

`load_lazy_attribute` is that `__getattr__`, ready to use. The `__init__`
keeps a map (exported name → module that defines it) and delegates:

```python
import importlib
import sys
import tempfile
from pathlib import Path

INIT: str = '''
from typing import TYPE_CHECKING

from tempest_common.lazy import load_lazy_attribute

if TYPE_CHECKING:
    from shop.reports import build_report as build_report

_ATTRIBUTES: dict[str, str] = {"build_report": "shop.reports"}

__all__: list[str] = ["build_report"]

if not TYPE_CHECKING:

    def __getattr__(name: str) -> object:
        return load_lazy_attribute(__name__, name, _ATTRIBUTES, globals())
'''

REPORTS: str = '''
def build_report(total: int) -> str:
    return f"total={total}"
'''

root = Path(tempfile.mkdtemp()) / "shop"
root.mkdir()
(root / "__init__.py").write_text(INIT, encoding="utf-8")
(root / "reports.py").write_text(REPORTS, encoding="utf-8")
sys.path.insert(0, str(root.parent))

shop = importlib.import_module("shop")
print("shop.reports" in sys.modules)  # False
print(shop.build_report(3))  # total=3
print("shop.reports" in sys.modules)  # True
print("build_report" in vars(shop))  # True
```

`import shop` did not load `shop.reports`; the first read of
`shop.build_report` did, and cached the name in the package's `globals()`.
From the second read on it is a plain lookup that skips the hook.

## The three answers

- **A name in the map:** imports the module that defines it, returns the
  object and caches it in `namespace`.
- **A submodule outside the map:** returns the submodule (`shop.reports`),
  as eager imports used to leave it reachable. Not cached.
- **Anything else:** `AttributeError`, with Python's own message
  (`module 'shop' has no attribute 'x'`).

!!! tip "Why the `if not TYPE_CHECKING`"
    A `__getattr__` the type checker can see makes it type **every** unknown
    attribute as the hook's return: a consumer's typo (`shop.buld_report`)
    stops being an error. The imports under `TYPE_CHECKING` give each name its
    real type, and the hook stays hidden.

## Recap

- The map, the `TYPE_CHECKING` imports and `__all__` list the same names.
- `load_lazy_attribute(__name__, name, _ATTRIBUTES, globals())` is the whole
  body of `__getattr__`.
- The module imports only the standard library: it runs before any optional
  dependency.
