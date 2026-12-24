---
description: "Streak of active days with monthly forgiveness in pure functions: StreakState, advance_streak, replay_streak and effective_streak."
---

# Streaks

Three training days in a row, seven study days in a row: the count looks like a
`+ 1`. What complicates it is the repeated event, the late one, the missed day
and the forgiveness that renews with the month.

`tempest_common.streak` holds that count in pure functions. They read neither
the clock nor the database: you store the `StreakState` and say which days were
missed.

## Full example

```python
from datetime import date

from tempest_common.streak import (
    StreakState,
    advance_streak,
    calendar_days_between,
    effective_streak,
)

state: StreakState = StreakState()
for day in (date(2026, 8, 3), date(2026, 8, 4), date(2026, 8, 5)):
    state = advance_streak(state, day)
print(state.current_days, state.longest_days)  # 3 3

state = advance_streak(state, date(2026, 8, 5))
print(state.current_days)  # 3

missed: list[date] = calendar_days_between(date(2026, 8, 5), date(2026, 8, 7))
print(missed)  # [datetime.date(2026, 8, 6)]
state = advance_streak(state, date(2026, 8, 7), missed, monthly_limit=2)
print(state.current_days, state.forgiven_by_month)  # 4 {'2026-08': 1}

today: date = date(2026, 8, 11)
missed = calendar_days_between(date(2026, 8, 7), today)
print(state.current_days)  # 4
print(effective_streak(state, today, missed, monthly_limit=2))  # 0
```

Step by step:

1. Three days in a row: the streak and the record are 3.
2. August 5 arrived again and **nothing changed**. A day equal to or before the
   last one is ignored, so repeating the event does no harm.
3. August 6 was missed. With `monthly_limit=2` it is forgiven: the streak goes
   on to 4 (the forgiven day does not count) and August has one forgiveness
   spent.
4. On August 11, three days were missed and only one forgiveness was left. The
   stored state still says 4, because nobody updated it; `effective_streak`
   says `0`, which is what the screen should show.

!!! tip "The day is the user's"
    Pass the local day, from `local_date(at, timezone)`. See
    [Dates and time zones](dates.md).

## Which days were missed

The product decides. `calendar_days_between` gives the days in the interval,
and you remove the neutral ones: the day off, the Sunday, the waiver.

```python
from datetime import date

from tempest_common.streak import StreakState, advance_streak, calendar_days_between

friday: date = date(2026, 8, 7)
monday: date = date(2026, 8, 10)
state: StreakState = StreakState(current_days=5, longest_days=5, last_day=friday)

missed: list[date] = [
    day for day in calendar_days_between(friday, monday) if day.weekday() < 5
]
print(missed)  # []
print(advance_streak(state, monday, missed).current_days)  # 6
```

## Forgiveness

`monthly_limit` is how many days can be forgiven per month; `0`, the default,
turns it off.

- Forgiveness is **all or nothing**: when the absence does not fit the limit,
  the streak starts again at 1 and nothing is spent.
- Each day is charged to the **month it was missed in**. Missing August 31 and
  September 1 spends one from each month.

```python
from datetime import date

from tempest_common.streak import StreakState, advance_streak

state: StreakState = StreakState(
    current_days=10,
    longest_days=10,
    last_day=date(2026, 8, 30),
    forgiven_by_month={"2026-08": 1},
)
missed: list[date] = [date(2026, 8, 31), date(2026, 9, 1)]
state = advance_streak(state, date(2026, 9, 2), missed, monthly_limit=2)
print(state.current_days)  # 11
print(state.forgiven_by_month)  # {'2026-08': 2, '2026-09': 1}
```

## Activity that arrives late

`advance_streak` only moves forward. When a record arrives for a day already
passed, rebuild the history with `replay_streak`. The order and the repetition
of the days do not change the result.

```python
from datetime import date

from tempest_common.streak import StreakState, replay_streak

missed: list[date] = [date(2026, 8, 2)]
before: StreakState = replay_streak(
    [date(2026, 8, 1), date(2026, 8, 3)], missed, monthly_limit=1
)
print(before.current_days, before.forgiven_by_month)  # 2 {'2026-08': 1}

after: StreakState = replay_streak(
    [date(2026, 8, 3), date(2026, 8, 1), date(2026, 8, 2)], missed, monthly_limit=1
)
print(after.current_days, after.forgiven_by_month)  # 3 {}
```

August 2 is no longer a missed day, and the forgiveness it had spent came back.

!!! warning "The limit applies to the whole history"
    `replay_streak` uses a single `monthly_limit`. If the product's limit
    changed along the way, rebuilding applies the new one to old months too.

## Storing the state

`StreakState` is a frozen [schema](schemas.md) with four fields. In a table,
they are three plain columns and one JSON:

| Field | Column |
| --- | --- |
| `current_days` | integer |
| `longest_days` | integer |
| `last_day` | date, null before the first day |
| `forgiven_by_month` | JSON, `{"YYYY-MM": count}` |

`StreakState.model_validate(row)` reads an ORM row with those names, and
`state.model_dump(mode="json")` returns what to write.

### Migrating from another format

Forgiveness is stored as a **counter per month**, keyed by
[`month_key`](dates.md). If your service stores it another way, convert it
once:

```python
from collections import Counter
from datetime import date

from tempest_common.streak import StreakState
from tempest_common.utils import month_key

forgiven_days: list[date] = [date(2026, 8, 3), date(2026, 8, 17), date(2026, 9, 1)]
from_days: dict[str, int] = dict(Counter(month_key(day) for day in forgiven_days))
print(from_days)  # {'2026-08': 2, '2026-09': 1}

used_month: date = date(2026, 9, 1)
used_count: int = 1
from_pair: dict[str, int] = {month_key(used_month): used_count}
print(from_pair)  # {'2026-09': 1}

state: StreakState = StreakState(
    current_days=4,
    longest_days=9,
    last_day=date(2026, 9, 2),
    forgiven_by_month=from_days,
)
print(state.forgiven_by_month["2026-09"])  # 1
```

- **A list of forgiven days:** count them by `month_key`.
- **One month and one counter** (reset at the turn): becomes a map with one
  key. Earlier months were not stored and are not needed to move forward.

If the old format charged the forgiveness to the month the person **came
back** in, and not to the month they missed, rebuild with `replay_streak` from
the days instead.

## Recap

- `advance_streak`: counts a day; a repeated or late one changes nothing.
- `replay_streak`: rebuilds the history when a late day arrives.
- `effective_streak`: the number to show today, spending no forgiveness.
- `forgive_missed_days`: the forgiveness math alone; `None` when it does not
  fit.
- Points, levels and badges stay in your service.
