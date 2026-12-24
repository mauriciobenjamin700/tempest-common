---
description: "O dia, a hora e as chaves de mês e semana no fuso local: local_date, início e fim do dia em UTC, formatos DD/MM/AAAA e o fuso de cada UF."
---

# Datas e fusos

O banco guarda UTC. Quem lê um recibo, filtra "hoje" ou espera um prazo usa o
relógio do lugar onde está. Entre 21h e meia-noite em Brasília, a data em UTC
**já é a do dia seguinte**: pegar `.date()` do valor do banco responde o dia
errado, sem erro nenhum.

As funções daqui recebem o instante **e** o fuso. Nenhuma lê o relógio.

## Exemplo completo

```python
from datetime import UTC, date, datetime

from tempest_common.utils import (
    format_local_datetime,
    local_date,
    local_day_end,
    local_day_start,
    timezone_for_uf,
)

starts_at: datetime = datetime(2026, 8, 23, 2, 30, tzinfo=UTC)

print(starts_at.date())  # 2026-08-23
print(local_date(starts_at, "America/Sao_Paulo"))  # 2026-08-22
print(format_local_datetime(starts_at, "America/Sao_Paulo"))  # 22/08/2026 23:30
print(format_local_datetime(starts_at, timezone_for_uf("AC")))  # 22/08/2026 21:30

today: date = local_date(starts_at, "America/Sao_Paulo")
print(local_day_start(today, "America/Sao_Paulo"))  # 2026-08-22 03:00:00+00:00
print(local_day_end(today, "America/Sao_Paulo"))  # 2026-08-23 03:00:00+00:00
```

Passo a passo:

1. `starts_at` é 2h30 do dia 23 em UTC. Em São Paulo ainda são 23h30 do dia
   **22**, e é isso que `local_date` responde.
2. `format_local_datetime` escreve o que vai para o ingresso. No Acre, o mesmo
   instante é 21h30.
3. `local_day_start` e `local_day_end` devolvem os limites do dia **em UTC**,
   prontos para a consulta.

!!! note "Datetime sem fuso é UTC"
    Um `datetime` sem `tzinfo` é lido como UTC, igual ao
    [`to_utc`](utils.md).

## Filtrar "hoje"

O fim do dia é **exclusivo**: é o começo do dia seguinte. Compare com `<`, e
nenhum instante cai em dois dias nem fica de fora.

```python
from datetime import UTC, date, datetime

from tempest_common.utils import local_day_end, local_day_start

zone: str = "America/Sao_Paulo"
orders: list[datetime] = [
    datetime(2026, 8, 22, 2, 59, tzinfo=UTC),
    datetime(2026, 8, 22, 3, 0, tzinfo=UTC),
    datetime(2026, 8, 23, 2, 59, tzinfo=UTC),
    datetime(2026, 8, 23, 3, 0, tzinfo=UTC),
]

start: datetime = local_day_start(date(2026, 8, 22), zone)
end: datetime = local_day_end(date(2026, 8, 22), zone)
print(len([order for order in orders if start <= order < end]))  # 2
```

Some 24 horas ao começo do dia e a conta erra na virada do horário de verão.
O fim calculado pelo calendário acerta:

```python
from datetime import date

from tempest_common.utils import local_day_end, local_day_start, to_local

zone: str = "America/Sao_Paulo"
short: date = date(2018, 11, 4)
long: date = date(2018, 2, 17)

print(local_day_end(short, zone) - local_day_start(short, zone))  # 23:00:00
print(local_day_end(long, zone) - local_day_start(long, zone))  # 1 day, 1:00:00
print(to_local(local_day_start(short, zone), zone))  # 2018-11-04 01:00:00-02:00
```

O dia 4 de novembro de 2018 não teve meia-noite em São Paulo: o relógio pulou
para 1h, e é aí que o dia começa.

## Chaves de mês e de semana

`month_key` e `iso_week_key` dão um texto por mês e por semana, bom para
agrupar, para chave de cache e para contador mensal. A ordem alfabética das
chaves é a ordem do calendário.

```python
from datetime import UTC, date, datetime

from tempest_common.utils import iso_week_key, local_date, month_key

print(month_key(date(2026, 8, 22)))  # 2026-08
print(iso_week_key(date(2026, 8, 22)))  # 2026-W34
print(iso_week_key(date(2027, 1, 1)))  # 2026-W53

paid_at: datetime = datetime(2026, 9, 1, 1, 0, tzinfo=UTC)
print(month_key(local_date(paid_at, "America/Sao_Paulo")))  # 2026-08
try:
    month_key(paid_at)
except TypeError as error:
    print(error)  # expected a date, got a datetime; take the local day first with local_date(at, timezone)
```

- A semana ISO tem **ano próprio**: 1º de janeiro de 2027 é da semana 53 de
  2026.
- As duas recebem um dia, não um instante. Passar um `datetime` levanta
  `TypeError`: o mês de um instante em UTC pode não ser o mês local.

## O fuso de cada UF

`timezone_for_uf` aceita a sigla (maiúscula ou minúscula) ou o
[`UFEnum`](br.md) e devolve o fuso **da capital**. Três estados têm mais de
um fuso na base IANA:

| UF | Fuso devolvido | O outro fuso do estado |
| --- | --- | --- |
| AM | `America/Manaus` (UTC-4) | `America/Eirunepe` (UTC-5), no oeste |
| PA | `America/Belem` (UTC-3) | `America/Santarem` (UTC-3), no oeste |
| PE | `America/Recife` (UTC-3) | `America/Noronha` (UTC-2), em Fernando de Noronha |

Para um lugar que não segue a capital, passe o fuso dele:

```python
from datetime import UTC, datetime

from tempest_common.utils import format_local_time, timezone_for_uf

at: datetime = datetime(2026, 8, 22, 12, 0, tzinfo=UTC)
print(timezone_for_uf("mt").key)  # America/Cuiaba
print(format_local_time(at, timezone_for_uf("PE")))  # 09:00
print(format_local_time(at, "America/Noronha"))  # 10:00
```

## Fuso inválido

O fuso é um `ZoneInfo` ou o nome dele na base IANA. Nome que não existe é
sempre o mesmo erro, o `ValidationValueError` com o código
`INVALID_TIMEZONE`, que o [catálogo de mensagens](i18n.md) traduz:

```python
from datetime import UTC, datetime

from tempest_common.errors import ValidationValueError
from tempest_common.utils import local_date

try:
    local_date(datetime(2026, 8, 22, tzinfo=UTC), "Brasilia")
except ValidationValueError as error:
    print(error.code)  # INVALID_TIMEZONE
    print(error)  # invalid timezone: 'Brasilia'; use an IANA key such as 'America/Sao_Paulo'
```

!!! info "Funciona em imagem sem base de fusos"
    O Python procura os fusos no sistema e, sem eles, no pacote `tzdata`. Ele
    é dependência base do `tempest-common`, então não há nada a instalar em
    imagem mínima nem no Windows.

## Recapitulando

- `to_local` e `local_date`: o instante no relógio e no calendário do lugar.
- `local_day_start` / `local_day_end`: limites do dia em UTC, fim exclusivo.
- `month_key` / `iso_week_key`: chaves de um **dia** já local.
- `format_local_date`, `format_local_time`, `format_local_datetime`:
  `22/08/2026`, `21:00`, `22/08/2026 21:00`.
- `timezone_for_uf`: o fuso da capital do estado.
