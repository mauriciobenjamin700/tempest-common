---
description: "Helpers pequenos do tempest-common: modify_dict para filtrar e estender dict, utcnow e to_utc para datetime em UTC."
---

# Utilitários

## Exemplo completo

```python
from datetime import datetime, timedelta, timezone

from tempest_common.utils import modify_dict, to_utc, utcnow

print(modify_dict({"a": 1, "secret": 2}, exclude=["secret"], include={"b": 3}))  # {'a': 1, 'b': 3}
print(utcnow().tzinfo)  # UTC
brasilia: timezone = timezone(timedelta(hours=-3))
print(to_utc(datetime(2026, 12, 19, 9, 0, tzinfo=brasilia)))  # 2026-12-19 12:00:00+00:00
print(to_utc(datetime(2026, 12, 19, 9, 0)))  # 2026-12-19 09:00:00+00:00
```

- `modify_dict(data, exclude=..., include=...)` tira chaves e acrescenta
  outras numa passada; `include` ganha das chaves que já existiam.
- `utcnow()` é o `datetime.now(UTC)` com fuso.
- `to_utc` converte um `datetime` com fuso para UTC, e trata um `datetime`
  **sem** fuso como se já fosse UTC.

## Recapitulando

- Use `utcnow()` em vez de `datetime.utcnow()`, que devolve `datetime` sem fuso.
