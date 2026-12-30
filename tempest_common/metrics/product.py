"""Product metrics in Redis: daily counts, unique visitors and funnels.

Redis layout, under ``prefix``, one key per name and day:

- ``<prefix>:count:<name>:<day>`` — an integer counter.
- ``<prefix>:unique:<name>:<day>`` — a HyperLogLog of the day's members.
- ``<prefix>:step:<step>:<day>`` — a HyperLogLog of the sessions that reached
  a funnel step that day.

A HyperLogLog keeps an estimate of how many distinct members it saw, not the
members, and several of them merge into one estimate. That is what makes "how
many different visitors this month" readable from daily keys.

Every write sets the key's expiry in the same script, to a fixed instant: the
end of the key's day plus the retention. A key can neither be left without an
expiry nor outlive the retention because somebody keeps writing to it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from types import TracebackType
from typing import TYPE_CHECKING, Final, Self

from tempest_common.metrics._redis_latency_scripts import as_list, text
from tempest_common.metrics.sink import SINK_LOGGER_NAME
from tempest_common.utils import utcnow

if TYPE_CHECKING:
    from tempest_common.metrics.redis_latency import LatencyRedisClient

DEFAULT_PRODUCT_RETENTION_DAYS: Final[int] = 90
"""Days a daily key stays readable after its day ends."""

MAX_PRODUCT_RETENTION_DAYS: Final[int] = 3650
"""Longest retention accepted, which also bounds the keys one read touches."""

_COUNT_LUA: Final[str] = """
redis.call('INCRBY', KEYS[1], ARGV[2])
redis.call('EXPIREAT', KEYS[1], ARGV[1])
return 1
"""

_UNIQUE_LUA: Final[str] = """
redis.call('PFADD', KEYS[1], ARGV[2])
redis.call('EXPIREAT', KEYS[1], ARGV[1])
return 1
"""

_BATCH_LUA: Final[str] = """
local ops = #KEYS
for i = 1, ops do
  local base = (i - 1) * 3
  local kind = ARGV[base + 1]
  local expire_at = ARGV[base + 2]
  local value = ARGV[base + 3]
  if kind == 'count' then
    redis.call('INCRBY', KEYS[i], value)
  else
    redis.call('PFADD', KEYS[i], value)
  end
  redis.call('EXPIREAT', KEYS[i], expire_at)
end
return ops
"""

_READ_COUNTS_LUA: Final[str] = """
local out = {}
for i, key in ipairs(KEYS) do
  out[i] = redis.call('GET', key) or '0'
end
return out
"""

_READ_UNIQUES_LUA: Final[str] = """
local out = {}
for i, key in ipairs(KEYS) do
  out[i] = redis.call('PFCOUNT', key)
end
out[#KEYS + 1] = redis.call('PFCOUNT', unpack(KEYS))
return out
"""

_UNION_LUA: Final[str] = "return redis.call('PFCOUNT', unpack(KEYS))"


@dataclass(frozen=True, slots=True)
class DailyCount:
    """One day of a series.

    Attributes:
        day (date): The day.
        value (int): The day's number; ``0`` when nothing was recorded.
    """

    day: date
    value: int


@dataclass(frozen=True, slots=True)
class DailySeries:
    """One number per day of an interval, and the interval's own number.

    Attributes:
        days (tuple[DailyCount, ...]): Every day of the interval, oldest
            first, days without data included.
        total (int): The number for the whole interval. For a count, the sum
            of the days. For unique members, how many distinct ones the
            interval saw, which is **not** the sum: who came on three days is
            one.
    """

    days: tuple[DailyCount, ...]
    total: int

    @property
    def points(self) -> list[tuple[str | date, float]]:
        """Return the days as chart points.

        The type is the one ``MetricSeries`` of ``tempest-fastapi-sdk`` takes,
        so ``MetricSeries(series.points)`` type-checks as is.

        Returns:
            list[tuple[str | date, float]]: ``(day, value)`` pairs, oldest
            first.
        """
        return [(item.day, float(item.value)) for item in self.days]


@dataclass(frozen=True, slots=True)
class FunnelStep:
    """How many sessions reached one step of a funnel.

    Attributes:
        step (str): The step's name.
        sessions (int): Distinct sessions that reached it in the interval.
        conversion (float | None): ``sessions`` over the first step's, from
            ``0.0`` up; ``None`` when nobody reached the first step.
    """

    step: str
    sessions: int
    conversion: float | None


class ProductMetricsBatch:
    """Buffer product-metric writes and send them in a single Redis ``EVAL``.

    Returned by :meth:`ProductMetrics.batch`. Queued calls are validated
    immediately and flushed atomically when the ``async with`` block exits
    cleanly. If the block raises, the buffer is discarded and nothing is
    written to Redis.
    """

    def __init__(self, metrics: ProductMetrics, *, strict: bool) -> None:
        """Initialize an empty batch bound to ``metrics``.

        Args:
            metrics (ProductMetrics): The owning metrics store.
            strict (bool): When ``True``, propagate Redis write errors
                instead of logging and dropping them.
        """
        self._metrics: ProductMetrics = metrics
        self._strict: bool = strict
        self._ops: list[tuple[str, str, int, str]] = []

    def count(self, name: str, day: date | None = None, *, amount: int = 1) -> None:
        """Queue a counter increment.

        Args:
            name (str): What happened (``"checkout.paid"``).
            day (date | None): The day; ``None`` is :meth:`ProductMetrics.today`.
            amount (int): How much to add; at least 1.

        Raises:
            ValueError: When ``name`` is empty or ``amount`` is below 1.
        """
        if amount < 1:
            raise ValueError("amount must be at least 1")
        key, expires_at = self._metrics._prepare_write("count", name, day)
        self._ops.append(("count", key, expires_at, str(amount)))

    def unique(self, name: str, member: str, day: date | None = None) -> None:
        """Queue a unique-member observation.

        Args:
            name (str): What is being counted (``"visit"``).
            member (str): Anonymized member identifier.
            day (date | None): The day; ``None`` is :meth:`ProductMetrics.today`.

        Raises:
            ValueError: When ``name`` or ``member`` is empty.
        """
        key, expires_at = self._metrics._prepare_write("unique", name, day)
        self._ops.append(("unique", key, expires_at, _required(member, "member")))

    def journey(self, step: str, session: str, day: date | None = None) -> None:
        """Queue a funnel-step observation.

        Args:
            step (str): The funnel step (``"signup.started"``).
            session (str): Anonymized session identifier.
            day (date | None): The day; ``None`` is :meth:`ProductMetrics.today`.

        Raises:
            ValueError: When ``step`` or ``session`` is empty.
        """
        key, expires_at = self._metrics._prepare_write("step", step, day)
        self._ops.append(("step", key, expires_at, _required(session, "session")))

    async def __aenter__(self) -> Self:
        """Enter the batch context and return ``self``."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Flush queued writes on clean exit; discard on exception."""
        if exc_type is not None or not self._ops:
            self._ops.clear()
            return
        ops = self._ops
        self._ops = []
        await self._metrics._write_batch(ops, strict=self._strict)


class ProductMetrics:
    """Count what users do, per day, in Redis.

    Writes are one atomic round trip each (or one round trip for a whole
    :meth:`batch`). By default, a write that Redis refuses is logged on
    ``tempest.metrics`` and dropped so a metric never breaks the request it
    measures; pass ``strict=True`` (on the constructor or per call) when
    the caller must know the write landed — for example in a backfill that
    deletes legacy keys afterwards. Reads always raise.

    **Members must arrive anonymized.** ``member`` and ``session`` are sent to
    Redis as given, and a Redis with ``appendonly`` writes them to its log. Pass
    a keyed hash (:func:`~tempest_common.redaction.hash_client_ip` for an IP),
    never an IP, an e-mail or a user id. The hash must be the same on every day
    of the interval you read: one that rotates daily makes the ``total`` of
    :meth:`uniques` the sum of the days.

    Reads touch one key per day in a single script, so the target is a
    standalone Redis (or one cluster slot, via a ``{hash tag}`` in ``prefix``).

    Attributes:
        prefix (str): Prefix of every key.
        retention_days (int): Days a key stays readable after its day ends.
        tz (tzinfo): Timezone that decides which day "today" is.
        strict (bool): Default failure mode for writes.
    """

    def __init__(
        self,
        client: LatencyRedisClient,
        *,
        prefix: str = "tempest:product",
        retention_days: int = DEFAULT_PRODUCT_RETENTION_DAYS,
        tz: tzinfo = UTC,
        clock: Callable[[], datetime] = utcnow,
        strict: bool = False,
    ) -> None:
        """Initialize the store.

        Args:
            client (LatencyRedisClient): The Redis client; only ``eval`` is
                called. ``redis.asyncio.Redis`` as is.
            prefix (str): Prefix of every key.
            retention_days (int): Days a key stays readable after its day
                ends, counted in UTC.
            tz (tzinfo): Timezone that decides which day "today" is, for the
                calls without ``day``.
            clock (Callable[[], datetime]): Returns the current instant,
                timezone-aware.
            strict (bool): When ``True``, write failures propagate instead
                of being logged and dropped. Defaults to ``False``.

        Raises:
            ValueError: When ``prefix`` is empty or ``retention_days`` is not
                between 1 and :data:`MAX_PRODUCT_RETENTION_DAYS`.
        """
        if not prefix:
            raise ValueError("prefix must not be empty")
        if not 1 <= retention_days <= MAX_PRODUCT_RETENTION_DAYS:
            raise ValueError(
                f"retention_days must be between 1 and {MAX_PRODUCT_RETENTION_DAYS}"
            )
        self.prefix: str = prefix
        self.retention_days: int = retention_days
        self.tz: tzinfo = tz
        self.strict: bool = strict
        self._client: LatencyRedisClient = client
        self._clock: Callable[[], datetime] = clock

    def today(self) -> date:
        """Return the current day in :attr:`tz`.

        Returns:
            date: The day a write without ``day`` is filed under.
        """
        return self._clock().astimezone(self.tz).date()

    def batch(self, *, strict: bool | None = None) -> ProductMetricsBatch:
        """Return an async context manager that sends queued writes in one ``EVAL``.

        Args:
            strict (bool | None): Override :attr:`strict` for this batch.
                ``None`` inherits the store's default.

        Returns:
            ProductMetricsBatch: The batch context manager.
        """
        return ProductMetricsBatch(
            self, strict=self.strict if strict is None else strict
        )

    async def count(
        self,
        name: str,
        day: date | None = None,
        *,
        amount: int = 1,
        strict: bool | None = None,
    ) -> None:
        """Add ``amount`` to ``name`` on ``day``.

        An amount above one is how an average is kept: add how many searches
        a session made when it buys, count the purchase under another name,
        and divide the two sums of the day.

        Args:
            name (str): What happened (``"checkout.paid"``). Low cardinality:
                each name keeps one key per day.
            day (date | None): The day; ``None`` is :meth:`today`.
            amount (int): How much to add; at least 1, so the count never
                goes down.
            strict (bool | None): Override :attr:`strict` for this write.

        Raises:
            ValueError: When ``name`` is empty or ``amount`` is below 1.
        """
        if amount < 1:
            raise ValueError("amount must be at least 1")
        await self._write(
            _COUNT_LUA,
            "count",
            name,
            day,
            str(amount),
            strict=self.strict if strict is None else strict,
        )

    async def unique(
        self,
        name: str,
        member: str,
        day: date | None = None,
        *,
        strict: bool | None = None,
    ) -> None:
        """Record that ``member`` did ``name`` on ``day``; repeats count once.

        Args:
            name (str): What is being counted (``"visit"``).
            member (str): Who, **already anonymized**: a keyed hash, never the
                IP or the user id.
            day (date | None): The day; ``None`` is :meth:`today`.
            strict (bool | None): Override :attr:`strict` for this write.

        Raises:
            ValueError: When ``name`` or ``member`` is empty.
        """
        await self._write(
            _UNIQUE_LUA,
            "unique",
            name,
            day,
            _required(member, "member"),
            strict=self.strict if strict is None else strict,
        )

    async def journey(
        self,
        step: str,
        session: str,
        day: date | None = None,
        *,
        strict: bool | None = None,
    ) -> None:
        """Record that ``session`` reached ``step``; repeats count once.

        Args:
            step (str): The funnel step (``"signup.started"``).
            session (str): The session, **already anonymized**. The same value
                in every step of the journey.
            day (date | None): The day; ``None`` is :meth:`today`.
            strict (bool | None): Override :attr:`strict` for this write.

        Raises:
            ValueError: When ``step`` or ``session`` is empty.
        """
        await self._write(
            _UNIQUE_LUA,
            "step",
            step,
            day,
            _required(session, "session"),
            strict=self.strict if strict is None else strict,
        )

    async def counts(self, name: str, start: date, end: date) -> DailySeries:
        """Read what :meth:`count` recorded, day by day.

        Args:
            name (str): The name given to :meth:`count`.
            start (date): First day, included.
            end (date): Last day, included.

        Returns:
            DailySeries: One value per day; ``total`` is their sum.

        Raises:
            ValueError: When ``name`` is empty, ``end`` is before ``start`` or
                the interval is longer than the retention.
        """
        days = self._days(start, end)
        values = await self._read(_READ_COUNTS_LUA, "count", name, days)
        return DailySeries(days=_daily(days, values), total=sum(values))

    async def uniques(self, name: str, start: date, end: date) -> DailySeries:
        """Read what :meth:`unique` recorded, day by day.

        Args:
            name (str): The name given to :meth:`unique`.
            start (date): First day, included.
            end (date): Last day, included.

        Returns:
            DailySeries: An estimate of the distinct members per day;
            ``total`` estimates the distinct members of the whole interval.

        Raises:
            ValueError: When ``name`` is empty, ``end`` is before ``start`` or
                the interval is longer than the retention.
        """
        days = self._days(start, end)
        *values, total = await self._read(_READ_UNIQUES_LUA, "unique", name, days)
        return DailySeries(days=_daily(days, values), total=total)

    async def funnel(
        self, steps: Sequence[str], start: date, end: date
    ) -> list[FunnelStep]:
        """Read how many sessions reached each step in the interval.

        Each step is counted on its own: a session that skipped a step still
        counts in the later one, so a step may show more sessions than the one
        before it.

        Args:
            steps (Sequence[str]): The steps given to :meth:`journey`, in
                funnel order.
            start (date): First day, included.
            end (date): Last day, included. A session that started on one day
                and finished on the next counts once.

        Returns:
            list[FunnelStep]: One entry per step, in the given order; empty
            when ``steps`` is empty.

        Raises:
            ValueError: When a step is empty, ``end`` is before ``start`` or
                the interval is longer than the retention.
        """
        days = self._days(start, end)
        funnel: list[FunnelStep] = []
        for step in steps:
            [sessions] = await self._read(_UNION_LUA, "step", step, days)
            first = funnel[0].sessions if funnel else sessions
            funnel.append(
                FunnelStep(
                    step=step,
                    sessions=sessions,
                    conversion=sessions / first if first else None,
                )
            )
        return funnel

    def _key(self, kind: str, name: str, day: date) -> str:
        """Build the key of one name and day.

        The day has a fixed width and comes last, so a name holding ``:``
        cannot collide with another one.

        Args:
            kind (str): ``"count"``, ``"unique"`` or ``"step"``.
            name (str): The metric or step name.
            day (date): The day.

        Returns:
            str: The Redis key.
        """
        return f"{self.prefix}:{kind}:{_required(name, 'name')}:{day.isoformat()}"

    def _day_of(self, day: date) -> date:
        """Drop the time of a ``datetime`` passed where a ``date`` goes.

        A ``datetime`` is a ``date`` to the type-checker, and its
        ``isoformat`` would name a key no read looks for.

        Args:
            day (date): The day, or a ``datetime``; an aware one is read in
                :attr:`tz`.

        Returns:
            date: The plain day.
        """
        if not isinstance(day, datetime):
            return day
        return day.date() if day.tzinfo is None else day.astimezone(self.tz).date()

    def _days(self, start: date, end: date) -> list[date]:
        """List the days of a closed interval.

        Args:
            start (date): First day.
            end (date): Last day.

        Returns:
            list[date]: Every day, oldest first.

        Raises:
            ValueError: When ``end`` is before ``start`` or the interval is
                longer than the retention, whose older days have expired and
                would read as zero.
        """
        first, last = self._day_of(start), self._day_of(end)
        length = (last - first).days + 1
        if length < 1:
            raise ValueError("end must not be before start")
        if length > self.retention_days + 1:
            raise ValueError(
                f"the interval has {length} days and the retention keeps "
                f"{self.retention_days} past days"
            )
        return [first + timedelta(days=offset) for offset in range(length)]

    def _prepare_write(self, kind: str, name: str, day: date | None) -> tuple[str, int]:
        """Resolve the Redis key and fixed expiry timestamp for a write.

        Args:
            kind (str): The key kind.
            name (str): The metric or step name.
            day (date | None): The day, or ``None`` for today.

        Returns:
            tuple[str, int]: ``(key, expires_at_unix_seconds)``.
        """
        filed = self.today() if day is None else self._day_of(day)
        key = self._key(kind, name, filed)
        expires = datetime.combine(
            filed + timedelta(days=self.retention_days + 1), time.min, tzinfo=UTC
        )
        return key, int(expires.timestamp())

    async def _write(
        self,
        script: str,
        kind: str,
        name: str,
        day: date | None,
        *args: str,
        strict: bool,
    ) -> None:
        """Run a write script, raising under ``strict`` or logging otherwise.

        Args:
            script (str): The Lua source.
            kind (str): The key kind.
            name (str): The metric or step name.
            day (date | None): The day, or ``None`` for today.
            *args (str): Arguments after the expiry.
            strict (bool): When ``True``, let Redis errors propagate.
        """
        key, expires_at = self._prepare_write(kind, name, day)
        try:
            await self._client.eval(script, 1, key, expires_at, *args)
        except Exception:
            if strict:
                raise
            logging.getLogger(SINK_LOGGER_NAME).warning(
                "product metric %s was not recorded", key, exc_info=True
            )

    async def _write_batch(
        self,
        ops: Sequence[tuple[str, str, int, str]],
        *,
        strict: bool,
    ) -> None:
        """Run queued writes atomically in a single ``EVAL``.

        Args:
            ops (Sequence[tuple[str, str, int, str]]):
                ``(kind, key, expires_at, value)`` entries to record.
            strict (bool): When ``True``, let Redis errors propagate.
        """
        keys = [key for _kind, key, _expires_at, _value in ops]
        args: list[str | int] = []
        for kind, _key, expires_at, value in ops:
            args.extend((kind, expires_at, value))
        try:
            await self._client.eval(_BATCH_LUA, len(keys), *keys, *args)
        except Exception:
            if strict:
                raise
            logging.getLogger(SINK_LOGGER_NAME).warning(
                "product metrics batch (%s) was not recorded",
                ", ".join(keys),
                exc_info=True,
            )

    async def _read(
        self, script: str, kind: str, name: str, days: Sequence[date]
    ) -> list[int]:
        """Run a read script over one key per day.

        Args:
            script (str): The Lua source.
            kind (str): The key kind.
            name (str): The metric or step name.
            days (Sequence[date]): The days to read.

        Returns:
            list[int]: The numbers the script returned.
        """
        keys = [self._key(kind, name, day) for day in days]
        reply = await self._client.eval(script, len(keys), *keys)
        items = as_list(reply) if isinstance(reply, list | tuple) else [reply]
        return [int(text(item)) for item in items]


def _required(value: str, label: str) -> str:
    """Refuse an empty identifier.

    Args:
        value (str): The value.
        label (str): What it is, for the message.

    Returns:
        str: ``value``.

    Raises:
        ValueError: When ``value`` is empty; as a member it would merge
            everybody without an identifier into one.
    """
    if not value:
        raise ValueError(f"{label} must not be empty")
    return value


def _daily(days: Sequence[date], values: Sequence[int]) -> tuple[DailyCount, ...]:
    """Pair each day with its value.

    Args:
        days (Sequence[date]): The days.
        values (Sequence[int]): One value per day.

    Returns:
        tuple[DailyCount, ...]: The pairs, in order.
    """
    return tuple(
        DailyCount(day=day, value=value)
        for day, value in zip(days, values, strict=True)
    )


__all__: list[str] = [
    "DEFAULT_PRODUCT_RETENTION_DAYS",
    "MAX_PRODUCT_RETENTION_DAYS",
    "DailyCount",
    "DailySeries",
    "FunnelStep",
    "ProductMetrics",
    "ProductMetricsBatch",
]
