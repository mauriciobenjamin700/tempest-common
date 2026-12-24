---
description: "Helpers pequenos do tempest-common: modify_dict, utcnow, to_utc e mask_url_password para mascarar credenciais em URLs."
---

# Utilitários

## Exemplo completo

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

- `modify_dict(data, exclude=..., include=...)` tira chaves e acrescenta
  outras numa passada; `include` ganha das chaves que já existiam.
- `utcnow()` é o `datetime.now(UTC)` com fuso.
- `to_utc` converte um `datetime` com fuso para UTC, e trata um `datetime`
  **sem** fuso como se já fosse UTC. Para o caminho de volta (o dia, a hora e
  o recibo no relógio local), veja [Datas e fusos](dates.md).
- `mask_url_password(url)` troca por `***` senhas no userinfo (inclusive
  com `@` e listas de hosts separadas por `,`) e parâmetros de query
  `password`, `passwd`, `pwd` e `secret`, sem importar SQLAlchemy.

## Recapitulando

- Use `utcnow()` em vez de `datetime.utcnow()`, que devolve `datetime` sem fuso.
- Use `mask_url_password()` antes de logar ou formatar qualquer DSN.
