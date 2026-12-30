---
description: "Use to count accesses per day, unique visitors and funnel conversion in Redis, with a retention; covers ProductMetrics, DailySeries and FunnelStep."
---

# Product metrics

How many orders per day? How many different people visited this month? How many
of those who started the sign-up finished it? `ProductMetrics` keeps those
answers in the Redis you already run, one day per key, and drops each day when
the retention ends.

!!! info "Installation"
    The store takes a ready client (`redis.asyncio.Redis`) and only calls
    `eval`. This package does not import `redis`: install the client your
    project uses. In tests, `uv add --dev "fakeredis[lua]"` runs the scripts.

## Complete example

```python
import asyncio
from datetime import date, timedelta

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import DailySeries, ProductMetrics

ANA: str = "8c1f0e6b"
BIA: str = "d42a97c3"


async def main() -> None:
    metrics: ProductMetrics = ProductMetrics(FakeAsyncRedis(), retention_days=90)
    today: date = metrics.today()
    yesterday: date = today - timedelta(days=1)

    await metrics.count("order.paid")
    await metrics.count("order.paid")
    orders: DailySeries = await metrics.counts("order.paid", yesterday, today)
    print([item.value for item in orders.days], orders.total)  # [0, 2] 2

    await metrics.unique("visit", ANA, yesterday)
    await metrics.unique("visit", ANA)
    await metrics.unique("visit", BIA)
    visits: DailySeries = await metrics.uniques("visit", yesterday, today)
    print([item.value for item in visits.days], visits.total)  # [1, 2] 2

    await metrics.journey("signup.started", ANA)
    await metrics.journey("signup.started", BIA)
    await metrics.journey("signup.finished", ANA)
    steps: list[str] = ["signup.started", "signup.finished"]
    for step in await metrics.funnel(steps, today, today):
        print(step.step, step.sessions, step.conversion)


asyncio.run(main())
```

The funnel prints:

```text
signup.started 2 1.0
signup.finished 1 0.5
```

* `counts`, `uniques` and `funnel` include the first and the last day. A day
  without data comes back as `0`.
* The `total` of `uniques` is how many **different** people the interval saw. Ana
  came on both days and counts once: it is 2, not 3.
* `conversion` is the share of the first step. Each step is counted on its own:
  whoever skipped a step still shows up in the next one.

!!! danger "Send the identifier already anonymized"
    `member` and `session` go to Redis as you passed them, and a Redis with
    `appendonly` writes both to disk. Pass a hash made with a secret key, never
    the IP, the e-mail or the user id.

## Visitors by IP

Use [`hash_client_ip`](client-ip.md) to turn the IP into a member. A value that
is not an IP returns `None`, and then there is nothing to count:

```python
import asyncio
from datetime import date, timedelta

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import ProductMetrics
from tempest_common.redaction import hash_client_ip

SECRET: str = "a-secret-of-the-service"


async def visit(metrics: ProductMetrics, ip: str, day: date) -> None:
    """Count the visitor without keeping the IP."""
    member: str | None = hash_client_ip(ip, SECRET, "visits")
    if member is not None:
        await metrics.unique("visit", member, day)


async def main() -> None:
    metrics: ProductMetrics = ProductMetrics(FakeAsyncRedis())
    today: date = metrics.today()
    yesterday: date = today - timedelta(days=1)
    for day in (yesterday, today):
        await visit(metrics, "203.0.113.45", day)
    await visit(metrics, "unknown", today)
    print((await metrics.uniques("visit", yesterday, today)).total)  # 1


asyncio.run(main())
```

!!! warning "A date in the purpose changes the `total`"
    With the date inside the purpose (`"visits:2026-12-24"`), the same person has
    one hash per day. Each day's count stays right, but the interval's `total`
    becomes the sum of the days. Keep the purpose fixed, or with the month
    (`"visits:2026-12"`), when you need unique visitors over the period.

## The unique number is an estimate

Uniques use the Redis HyperLogLog: it does not keep who came, only an estimate
of how many. That keeps the key small and lets different days be added up
without counting anybody twice.

On a Redis 7.4, with 100,000 members and 30 repetitions, the mean (RMS) error was
0.64% and the largest 1.57%. A key took 440 bytes with 100 members and about
14 KB with 10,000 or more. The numbers of `count` are exact.

## Retention

Use `retention_days` to say for how many days a finished day stays readable (90
by default, up to 3650).

* The deadline is fixed: the end of the day, in UTC, plus the retention. Writing
  again does not extend it.
* An interval longer than the retention raises `ValueError`, because the dropped
  days would show as zero.
* Writing to a day already past the retention leaves no key.

## Which day is today

Without `day`, a write goes to the current day in UTC. In Brazil the UTC day
turns at 21:00, so pass the timezone of your report:

```python
from datetime import date
from zoneinfo import ZoneInfo

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import ProductMetrics

metrics: ProductMetrics = ProductMetrics(
    FakeAsyncRedis(), tz=ZoneInfo("America/Sao_Paulo")
)
today: date = metrics.today()
```

## When Redis fails

* A **write** that fails is logged on `tempest.metrics` and dropped: the metric
  does not break the request. The log carries the key's name, without the member.
* A **read** that fails raises: a dashboard must not show zero when Redis is
  down.

When the caller must confirm the write landed — for example in a backfill that
deletes a legacy key afterwards — pass `strict=True` on the constructor or on
the call. To send several writes in one atomic round trip, use
`async with metrics.batch()`:

```python
import asyncio
from datetime import date

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import ProductMetrics


async def main() -> None:
    metrics: ProductMetrics = ProductMetrics(FakeAsyncRedis(), strict=True)
    today: date = metrics.today()

    async with metrics.batch() as batch:
        batch.count("visits", today, amount=10)
        batch.unique("visit", "8c1f0e6b", today)

    print((await metrics.counts("visits", today, today)).total)  # 10


asyncio.run(main())
```

A read touches one key per day in a single script, so the target is a standalone
Redis (or one cluster slot, with a `{hash tag}` in `prefix`).

!!! info "In `tempest-fastapi-sdk`"
    `MetricSeries(series.points)` draws the series in the admin, and
    `MetricTrend(value=current.total, previous=before.total)` compares two
    periods.

## Recap

- `count` adds up, `unique` counts different people, `journey` marks a funnel
  step.
- `count(name, amount=7)` adds 7 in a single call. It is how an average is
  kept: when the session buys, add how many searches it made, count the purchase
  under another name, and divide the two sums of the day. An `amount` below 1
  raises `ValueError`.
- `counts` and `uniques` return a `DailySeries`, with `days`, `total` and
  `points`; `funnel` returns one `FunnelStep` per step.
- Each day expires on its own at the end of the retention.
- Anonymize the member and the session before calling.
