---
description: "Small tempest-common helpers: modify_dict, utcnow, to_utc and mask_url_password to mask credentials inside connection URLs."
---

# Utilities

## Complete example

```python
from datetime import datetime, timedelta, timezone

from tempest_common.utils import mask_url_password, modify_dict, to_utc, utcnow

print(modify_dict({"a": 1, "secret": 2}, exclude=["secret"], include={"b": 3}))  # {'a': 1, 'b': 3}
print(utcnow().tzinfo)  # UTC
brasilia: timezone = timezone(timedelta(hours=-3))
print(to_utc(datetime(2026, 12, 19, 9, 0, tzinfo=brasilia)))  # 2026-12-19 12:00:00+00:00
print(to_utc(datetime(2026, 12, 19, 9, 0)))  # 2026-12-19 09:00:00+00:00
print(mask_url_password("redis://:s3cret@cache.local:6379/0"))  # redis://:***@cache.local:6379/0
print(mask_url_password("amqp://u:p@ss@h1,u:pw2@h2/?password=zzz"))  # amqp://u:***@h1,u:***@h2/?password=***
```

- `modify_dict(data, exclude=..., include=...)` drops keys and adds others
  in one pass; `include` wins over keys already present.
- `utcnow()` is `datetime.now(UTC)`, timezone-aware.
- `to_utc` converts an aware `datetime` to UTC, and treats a naive
  `datetime` as if it were already UTC. For the way back (the day, the time and
  the receipt on the local clock), see [Dates and time zones](dates.md).
- `mask_url_password(url)` replaces passwords in userinfo (including `@`
  and comma-separated host lists) and query parameters (`password`,
  `passwd`, `pwd`, `secret`) with `***`, without importing SQLAlchemy.

## Recap

- Use `utcnow()` instead of `datetime.utcnow()`, which returns a naive `datetime`.
- Use `mask_url_password()` before logging or formatting any DSN.
