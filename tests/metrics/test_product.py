"""Tests for :mod:`tempest_common.metrics.product`."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from fakeredis import FakeAsyncRedis

from tempest_common.metrics import (
    MAX_PRODUCT_RETENTION_DAYS,
    DailyCount,
    FunnelStep,
    ProductMetrics,
)

TODAY: date = datetime.now(tz=UTC).date()
"""The real day: Redis compares ``EXPIREAT`` with its own clock."""

YESTERDAY: date = TODAY - timedelta(days=1)


@pytest.fixture
def redis() -> FakeAsyncRedis:
    """A fresh fake Redis."""
    return FakeAsyncRedis()


@pytest.fixture
def metrics(redis: FakeAsyncRedis) -> ProductMetrics:
    """A store keeping 30 days."""
    return ProductMetrics(redis, prefix="p", retention_days=30)


class _BrokenRedis:
    """A client whose server is gone."""

    async def eval(self, script: str, numkeys: int, /, *args: object) -> object:
        """Fail like a refused connection."""
        raise ConnectionError("redis is down")


class TestCounts:
    """Daily counters."""

    async def test_adds_up_per_day_and_fills_the_gaps(
        self, metrics: ProductMetrics
    ) -> None:
        """A day without data is a zero, not a missing point."""
        start = TODAY - timedelta(days=2)
        await metrics.count("order", start)
        await metrics.count("order")
        await metrics.count("order")
        await metrics.count("refund")

        series = await metrics.counts("order", start, TODAY)

        assert series.days == (
            DailyCount(start, 1),
            DailyCount(YESTERDAY, 0),
            DailyCount(TODAY, 2),
        )
        assert series.total == 3
        assert series.points == [(start, 1.0), (YESTERDAY, 0.0), (TODAY, 2.0)]

    async def test_an_amount_is_added_in_one_call(
        self, metrics: ProductMetrics, redis: FakeAsyncRedis
    ) -> None:
        day = metrics.today()
        await metrics.count("searches", amount=5)
        await metrics.count("searches", day, amount=2)
        await metrics.count("searches")

        series = await metrics.counts("searches", day, day)

        assert series.total == 8
        [key] = await redis.keys("*")
        assert await redis.ttl(key) > 0

    @pytest.mark.parametrize("amount", [0, -1])
    async def test_an_amount_below_one_is_refused(
        self, metrics: ProductMetrics, redis: FakeAsyncRedis, amount: int
    ) -> None:
        with pytest.raises(ValueError, match="amount"):
            await metrics.count("searches", amount=amount)

        assert await redis.keys("*") == []

    async def test_decoded_replies_are_read_too(self) -> None:
        """A client with ``decode_responses=True`` answers ``str``."""
        metrics = ProductMetrics(FakeAsyncRedis(decode_responses=True))
        await metrics.count("order")
        assert (await metrics.counts("order", TODAY, TODAY)).total == 1


class TestUniques:
    """Distinct members per day and over the interval."""

    async def test_the_total_is_distinct_members_not_the_sum(
        self, metrics: ProductMetrics
    ) -> None:
        """Who came on two days is one visitor of the interval."""
        for day in (YESTERDAY, TODAY):
            await metrics.unique("visit", "ana", day)
        await metrics.unique("visit", "ana")
        await metrics.unique("visit", "bia")

        series = await metrics.uniques("visit", YESTERDAY, TODAY)

        assert [item.value for item in series.days] == [1, 2]
        assert series.total == 2


class TestFunnel:
    """Sessions per step."""

    async def test_conversion_is_the_share_of_the_first_step(
        self, metrics: ProductMetrics
    ) -> None:
        """A session crossing midnight counts once in each step."""
        for session in ("s1", "s2", "s3", "s4"):
            await metrics.journey("started", session, YESTERDAY)
        await metrics.journey("started", "s1", TODAY)
        await metrics.journey("paid", "s1", TODAY)

        assert await metrics.funnel(["started", "paid"], YESTERDAY, TODAY) == [
            FunnelStep("started", 4, 1.0),
            FunnelStep("paid", 1, 0.25),
        ]

    async def test_nobody_in_the_first_step_has_no_conversion(
        self, metrics: ProductMetrics
    ) -> None:
        """No division by zero; an empty funnel is an empty list."""
        assert await metrics.funnel(["started", "paid"], TODAY, TODAY) == [
            FunnelStep("started", 0, None),
            FunnelStep("paid", 0, None),
        ]
        assert await metrics.funnel([], TODAY, TODAY) == []

    async def test_a_step_and_a_unique_of_the_same_name_are_apart(
        self, metrics: ProductMetrics
    ) -> None:
        """Each kind has its own keys."""
        await metrics.journey("visit", "s1")
        await metrics.count("visit")
        assert (await metrics.uniques("visit", TODAY, TODAY)).total == 0
        assert (await metrics.counts("visit", TODAY, TODAY)).total == 1


class TestRetention:
    """Every key expires, at a fixed instant."""

    async def test_every_kind_of_key_expires_with_its_day(
        self, metrics: ProductMetrics, redis: FakeAsyncRedis
    ) -> None:
        """The instant is the end of the day plus the retention, in UTC."""
        await metrics.count("a", YESTERDAY)
        await metrics.unique("b", "m", YESTERDAY)
        await metrics.journey("c", "s", YESTERDAY)

        end = datetime.combine(TODAY, datetime.min.time(), tzinfo=UTC)
        expected = int((end + timedelta(days=30)).timestamp())
        keys = await redis.keys("*")
        assert len(keys) == 3
        for key in keys:
            assert await redis.expiretime(key) == expected

    async def test_writing_again_does_not_extend_the_expiry(
        self, metrics: ProductMetrics, redis: FakeAsyncRedis
    ) -> None:
        """A busy day does not outlive the retention."""
        await metrics.count("a")
        [key] = await redis.keys("*")
        before = await redis.expiretime(key)
        await metrics.count("a")
        assert await redis.expiretime(key) == before

    async def test_a_day_past_the_retention_is_not_kept(
        self, metrics: ProductMetrics, redis: FakeAsyncRedis
    ) -> None:
        """Importing an old day leaves no key behind."""
        await metrics.count("a", TODAY - timedelta(days=31))
        assert await redis.keys("*") == []

    async def test_the_whole_retention_is_readable(
        self, metrics: ProductMetrics
    ) -> None:
        """The oldest readable day is ``retention_days`` ago."""
        oldest = TODAY - timedelta(days=30)
        await metrics.count("a", oldest)
        assert (await metrics.counts("a", oldest, TODAY)).total == 1

    async def test_the_longest_retention_reads_in_one_script(self) -> None:
        """Every day of the longest interval fits one ``PFCOUNT``."""
        metrics = ProductMetrics(
            FakeAsyncRedis(), retention_days=MAX_PRODUCT_RETENTION_DAYS
        )
        start = TODAY - timedelta(days=MAX_PRODUCT_RETENTION_DAYS)
        await metrics.unique("visit", "ana", start)
        await metrics.unique("visit", "ana")
        series = await metrics.uniques("visit", start, TODAY)
        assert len(series.days) == MAX_PRODUCT_RETENTION_DAYS + 1
        assert series.total == 1


class TestDays:
    """Which day a write lands on."""

    async def test_today_follows_the_timezone(self, redis: FakeAsyncRedis) -> None:
        """At 01:00 UTC it is still the day before in Brasilia."""
        brasilia = timezone(timedelta(hours=-3))
        at = datetime.combine(TODAY, datetime.min.time(), tzinfo=UTC) + timedelta(
            hours=1
        )
        metrics = ProductMetrics(redis, prefix="p", tz=brasilia, clock=lambda: at)
        await metrics.count("a")
        assert metrics.today() == YESTERDAY
        assert await redis.keys("*") == [f"p:count:a:{YESTERDAY}".encode()]

    async def test_a_datetime_is_read_as_its_day(self, redis: FakeAsyncRedis) -> None:
        """A ``datetime`` type-checks as a ``date`` and must not name a key."""
        brasilia = timezone(timedelta(hours=-3))
        metrics = ProductMetrics(redis, prefix="p", tz=brasilia)
        midnight = datetime.combine(TODAY, datetime.min.time())
        await metrics.count("a", midnight)
        await metrics.count("a", midnight.replace(tzinfo=UTC))
        series = await metrics.counts("a", midnight - timedelta(days=1), midnight)
        assert [item.value for item in series.days] == [1, 1]


class TestFailures:
    """A write never breaks the request; a wrong argument says so."""

    async def test_a_write_is_logged_and_dropped(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The log names the key, never the member."""
        metrics = ProductMetrics(_BrokenRedis(), prefix="p")
        with caplog.at_level("WARNING", logger="tempest.metrics"):
            await metrics.count("a", TODAY)
            await metrics.unique("b", "hash-of-ana", TODAY)
            await metrics.journey("c", "hash-of-ana", TODAY)
        assert [record.getMessage() for record in caplog.records] == [
            f"product metric p:count:a:{TODAY} was not recorded",
            f"product metric p:unique:b:{TODAY} was not recorded",
            f"product metric p:step:c:{TODAY} was not recorded",
        ]
        assert "hash-of-ana" not in caplog.text

    async def test_a_read_raises(self) -> None:
        """A dashboard must not show zero for "Redis is down"."""
        with pytest.raises(ConnectionError):
            await ProductMetrics(_BrokenRedis()).counts("a", TODAY, TODAY)

    async def test_empty_identifiers_are_refused(self, metrics: ProductMetrics) -> None:
        """An empty member would merge everybody without one."""
        with pytest.raises(ValueError, match="name"):
            await metrics.count("")
        with pytest.raises(ValueError, match="member"):
            await metrics.unique("visit", "")
        with pytest.raises(ValueError, match="session"):
            await metrics.journey("started", "")

    async def test_bad_intervals_are_refused(self, metrics: ProductMetrics) -> None:
        """Reversed, or longer than what the retention still holds."""
        with pytest.raises(ValueError, match="before start"):
            await metrics.counts("a", TODAY, YESTERDAY)
        with pytest.raises(ValueError, match="retention"):
            await metrics.counts("a", TODAY - timedelta(days=31), TODAY)

    @pytest.mark.parametrize("days", [0, MAX_PRODUCT_RETENTION_DAYS + 1])
    def test_bad_settings_are_refused(self, days: int) -> None:
        """The retention is bounded on both sides, and the prefix required."""
        with pytest.raises(ValueError, match="retention_days"):
            ProductMetrics(FakeAsyncRedis(), retention_days=days)
        with pytest.raises(ValueError, match="prefix"):
            ProductMetrics(FakeAsyncRedis(), prefix="")


class _CountingRedis:
    """Wrapper around ``FakeAsyncRedis`` that counts ``eval`` round trips."""

    def __init__(self, inner: FakeAsyncRedis) -> None:
        self.inner: FakeAsyncRedis = inner
        self.eval_calls: int = 0

    async def eval(
        self, script: str, numkeys: int, /, *keys_and_args: object
    ) -> object:
        """Forward ``eval`` and increment the call counter."""
        self.eval_calls += 1
        return await self.inner.eval(script, numkeys, *keys_and_args)


class TestStrictAndBatch:
    """Strict failure propagation and single-EVAL batched writes."""

    async def test_strict_constructor_propagates_write_errors(self) -> None:
        """A backfill configured with ``strict=True`` sees Redis write failures."""
        metrics = ProductMetrics(_BrokenRedis(), prefix="p", strict=True)
        with pytest.raises(ConnectionError):
            await metrics.count("visits", TODAY, amount=5)
        with pytest.raises(ConnectionError):
            await metrics.unique("visit", "hash-1", TODAY)
        with pytest.raises(ConnectionError):
            await metrics.journey("started", "sess-1", TODAY)

    async def test_per_call_strict_overrides_store_default(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Per-call ``strict`` works in both directions."""
        lenient = ProductMetrics(_BrokenRedis(), prefix="p", strict=False)
        with pytest.raises(ConnectionError):
            await lenient.count("visits", TODAY, strict=True)

        strict = ProductMetrics(_BrokenRedis(), prefix="p", strict=True)
        with caplog.at_level("WARNING", logger="tempest.metrics"):
            await strict.count("visits", TODAY, strict=False)
        assert f"product metric p:count:visits:{TODAY} was not recorded" in caplog.text

    async def test_batch_records_all_writes_in_one_eval(self) -> None:
        """N writes inside ``async with metrics.batch()`` cost one round trip."""
        inner = FakeAsyncRedis()
        client = _CountingRedis(inner)
        metrics = ProductMetrics(client, prefix="p", retention_days=30)

        async with metrics.batch() as batch:
            batch.count("visits", TODAY, amount=3)
            batch.unique("visit", "ana", TODAY)
            batch.journey("signup.started", "s1", TODAY)

        assert client.eval_calls == 1
        assert (await metrics.counts("visits", TODAY, TODAY)).total == 3
        assert (await metrics.uniques("visit", TODAY, TODAY)).total == 1
        [step] = await metrics.funnel(["signup.started"], TODAY, TODAY)
        assert step.sessions == 1
        for key in await inner.keys("*"):
            assert await inner.ttl(key) > 0

    async def test_empty_batch_makes_no_call(self) -> None:
        """An empty batch does not hit Redis."""
        client = _CountingRedis(FakeAsyncRedis())
        metrics = ProductMetrics(client, prefix="p")
        async with metrics.batch():
            pass
        assert client.eval_calls == 0

    async def test_batch_is_discarded_when_body_raises(self) -> None:
        """An exception inside the block aborts before flushing to Redis."""
        client = _CountingRedis(FakeAsyncRedis())
        metrics = ProductMetrics(client, prefix="p")
        with pytest.raises(RuntimeError, match="boom"):
            async with metrics.batch() as batch:
                batch.count("visits", TODAY)
                raise RuntimeError("boom")
        assert client.eval_calls == 0

    async def test_batch_respects_strict_and_lenient_modes(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Strict batch raises; lenient batch logs keys without members."""
        strict = ProductMetrics(_BrokenRedis(), prefix="p", strict=True)
        with pytest.raises(ConnectionError):
            async with strict.batch() as batch:
                batch.count("a", TODAY)

        lenient = ProductMetrics(_BrokenRedis(), prefix="p", strict=False)
        with caplog.at_level("WARNING", logger="tempest.metrics"):
            async with lenient.batch() as batch:
                batch.count("a", TODAY)
                batch.unique("b", "secret-member", TODAY)
        assert f"p:count:a:{TODAY}" in caplog.text
        assert f"p:unique:b:{TODAY}" in caplog.text
        assert "secret-member" not in caplog.text
