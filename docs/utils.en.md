---
description: "Small tempest-common helpers: modify_dict to filter and extend a dict, utcnow and to_utc for UTC datetimes."
---

# Utilities

## Complete example

```python
from datetime import datetime, timedelta, timezone

from tempest_common.utils import modify_dict, to_utc, utcnow

print(modify_dict({"a": 1, "secret": 2}, exclude=["secret"], include={"b": 3}))  # {'a': 1, 'b': 3}
print(utcnow().tzinfo)  # UTC
brasilia: timezone = timezone(timedelta(hours=-3))
print(to_utc(datetime(2026, 12, 19, 9, 0, tzinfo=brasilia)))  # 2026-12-19 12:00:00+00:00
print(to_utc(datetime(2026, 12, 19, 9, 0)))  # 2026-12-19 09:00:00+00:00
```

- `modify_dict(data, exclude=..., include=...)` drops keys and adds others
  in one pass; `include` wins over keys already present.
- `utcnow()` is `datetime.now(UTC)`, timezone-aware.
- `to_utc` converts an aware `datetime` to UTC, and treats a naive
  `datetime` as if it were already UTC.

## Recap

- Use `utcnow()` instead of `datetime.utcnow()`, which returns a naive `datetime`.
