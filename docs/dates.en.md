---
description: "The local day, clock and month/week keys: local_date, day start and end in UTC, DD/MM/YYYY formats and the zone of each Brazilian state."
---

# Dates and time zones

The database keeps UTC. Whoever reads a receipt, filters "today" or waits for
a due date follows the clock of the place they are in. Between 21:00 and
midnight in Brasília, the UTC date is **already the next one**: taking
`.date()` of the stored value answers the wrong day, with no error at all.

The functions here take the instant **and** the zone. None of them reads the
clock.

## Full example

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

Step by step:

1. `starts_at` is 02:30 on the 23rd in UTC. In São Paulo it is still 23:30 on
   the **22nd**, and that is what `local_date` answers.
2. `format_local_datetime` writes what goes on the ticket. In Acre the same
   instant is 21:30.
3. `local_day_start` and `local_day_end` return the bounds of the day **in
   UTC**, ready for the query.

!!! note "A naive datetime is UTC"
    A `datetime` without `tzinfo` is read as UTC, as in
    [`to_utc`](utils.md).

## Filtering "today"

The end of the day is **exclusive**: it is the start of the next one. Compare
with `<`, and no instant falls on two days or on none.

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

Add 24 hours to the start of the day and the result is wrong when daylight
saving changes. The end taken from the calendar is right:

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

November 4, 2018 had no midnight in São Paulo: the clock jumped to 01:00, and
that is where the day starts.

## Month and week keys

`month_key` and `iso_week_key` give one text per month and per week, good for
grouping, for a cache key and for a monthly counter. The alphabetical order of
the keys is the calendar order.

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

- The ISO week has **its own year**: January 1, 2027 belongs to week 53 of
  2026.
- Both take a day, not an instant. Passing a `datetime` raises `TypeError`:
  the month of a UTC instant may not be the local month.

## The zone of each state

`timezone_for_uf` takes the acronym (upper or lower case) or the
[`UFEnum`](br.md) and returns the zone **of the capital**. Three states have
more than one zone in the IANA database:

| UF | Zone returned | The state's other zone |
| --- | --- | --- |
| AM | `America/Manaus` (UTC-4) | `America/Eirunepe` (UTC-5), in the west |
| PA | `America/Belem` (UTC-3) | `America/Santarem` (UTC-3), in the west |
| PE | `America/Recife` (UTC-3) | `America/Noronha` (UTC-2), in Fernando de Noronha |

For a place that does not follow the capital, pass its own zone:

```python
from datetime import UTC, datetime

from tempest_common.utils import format_local_time, timezone_for_uf

at: datetime = datetime(2026, 8, 22, 12, 0, tzinfo=UTC)
print(timezone_for_uf("mt").key)  # America/Cuiaba
print(format_local_time(at, timezone_for_uf("PE")))  # 09:00
print(format_local_time(at, "America/Noronha"))  # 10:00
```

## Invalid zone

The zone is a `ZoneInfo` or its name in the IANA database. A name that does
not exist is always the same error, `ValidationValueError` with the code
`INVALID_TIMEZONE`, which the [message catalog](i18n.md) translates:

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

!!! info "It works in an image without a time zone database"
    Python looks for zones in the system and, without them, in the `tzdata`
    package. It is a base dependency of `tempest-common`, so there is nothing
    to install in a minimal image or on Windows.

## Recap

- `to_local` and `local_date`: the instant on the local clock and calendar.
- `local_day_start` / `local_day_end`: the day's bounds in UTC, end exclusive.
- `month_key` / `iso_week_key`: keys of a **day** that is already local.
- `format_local_date`, `format_local_time`, `format_local_datetime`:
  `22/08/2026`, `21:00`, `22/08/2026 21:00`.
- `timezone_for_uf`: the zone of the state's capital.
