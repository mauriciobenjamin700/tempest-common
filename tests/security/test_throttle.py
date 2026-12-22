"""Tests for :mod:`tempest_common.security.throttle`.

Ported from ``tempest-fastapi-sdk``'s ``tests/utils/test_throttle.py``; the
``Retry-After`` header is the SDK's, here the cooldown is in ``details``.
"""

from typing import Any

import pytest

from tempest_common.errors import TooManyRequestsError
from tempest_common.security import (
    AttemptThrottle,
    InMemoryThrottleBackend,
    ThrottleBackend,
    ThrottleStatus,
)


class FakeRedis:
    """Minimal async fixed-window backend backed by a dict."""

    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.ttls: dict[str, int] = {}

    async def incr(self, name: str) -> int:
        self.values[name] = self.values.get(name, 0) + 1
        return self.values[name]

    async def expire(self, name: str, seconds: int) -> None:
        self.ttls[name] = seconds

    async def ttl(self, name: str) -> int:
        return self.ttls.get(name, -2)

    async def get(self, name: str) -> Any:
        return self.values.get(name)

    async def delete(self, name: str) -> None:
        self.values.pop(name, None)
        self.ttls.pop(name, None)


class ExplodingRedis:
    """Backend whose every operation raises, to exercise fail-open."""

    async def incr(self, name: str) -> int:
        raise RuntimeError("down")

    async def expire(self, name: str, seconds: int) -> None:
        raise RuntimeError("down")

    async def ttl(self, name: str) -> int:
        raise RuntimeError("down")

    async def get(self, name: str) -> Any:
        raise RuntimeError("down")

    async def delete(self, name: str) -> None:
        raise RuntimeError("down")


def _throttle(backend: Any, **kw: Any) -> AttemptThrottle:
    return AttemptThrottle(
        backend,
        max_attempts=kw.pop("max_attempts", 3),
        window_seconds=kw.pop("window_seconds", 900),
        **kw,
    )


class TestConfig:
    def test_rejects_bad_max_attempts(self) -> None:
        with pytest.raises(ValueError):
            AttemptThrottle(FakeRedis(), max_attempts=0, window_seconds=60)

    def test_rejects_bad_window(self) -> None:
        with pytest.raises(ValueError):
            AttemptThrottle(FakeRedis(), max_attempts=1, window_seconds=0)


class TestHitAndStatus:
    async def test_hit_increments_and_sets_ttl_once(self) -> None:
        redis = FakeRedis()
        t = _throttle(redis, window_seconds=900)
        await t.hit("k")
        assert redis.ttls["throttle:k"] == 900
        s = await t.hit("k")
        assert s.attempts == 2 and s.blocked is False

    async def test_blocks_at_max_attempts(self) -> None:
        t = _throttle(FakeRedis(), max_attempts=3)
        await t.hit("k")
        await t.hit("k")
        s = await t.hit("k")
        assert s.attempts == 3
        assert s.blocked is True
        assert s.retry_after_seconds > 0

    async def test_status_is_read_only(self) -> None:
        redis = FakeRedis()
        t = _throttle(redis)
        await t.hit("k")
        before = redis.values["throttle:k"]
        await t.status("k")
        assert redis.values["throttle:k"] == before

    async def test_reset_clears_counter(self) -> None:
        redis = FakeRedis()
        t = _throttle(redis)
        await t.hit("k")
        await t.reset("k")
        assert "throttle:k" not in redis.values
        assert (await t.status("k")).attempts == 0

    async def test_namespace_isolates_keys(self) -> None:
        redis = FakeRedis()
        a = _throttle(redis, namespace="login")
        b = _throttle(redis, namespace="otp")
        await a.hit("k")
        assert (await b.status("k")).attempts == 0


class TestRaiseIfBlocked:
    async def test_raises_when_blocked(self) -> None:
        t = _throttle(FakeRedis(), max_attempts=1)
        await t.hit("k")
        with pytest.raises(TooManyRequestsError) as exc:
            await t.raise_if_blocked("k")
        assert type(exc.value) is TooManyRequestsError
        assert exc.value.status_code == 429
        assert exc.value.code == "TOO_MANY_REQUESTS"
        assert exc.value.details == {"retry_after_seconds": 900}

    async def test_custom_class_and_message(self) -> None:
        class LoginThrottledError(TooManyRequestsError):
            code: str = "LOGIN_THROTTLED"

        t = _throttle(FakeRedis(), max_attempts=1)
        await t.hit("k")
        with pytest.raises(LoginThrottledError) as exc:
            await t.raise_if_blocked(
                "k", message="slow down", exception=LoginThrottledError
            )
        assert exc.value.code == "LOGIN_THROTTLED"
        assert exc.value.message == "slow down"
        with pytest.raises(LoginThrottledError):
            await t.reserve("k", exception=LoginThrottledError)

    async def test_the_default_goes_through_make_error(self) -> None:
        """The default class reaches a registered replacement."""
        from tempest_common.errors import register_error_class

        class RegisteredThrottledError(TooManyRequestsError):
            code: str = "TOO_MANY_REQUESTS"

        previous = register_error_class(TooManyRequestsError, RegisteredThrottledError)
        try:
            t = _throttle(FakeRedis(), max_attempts=1)
            await t.hit("k")
            with pytest.raises(RegisteredThrottledError) as exc:
                await t.raise_if_blocked("k")
            with pytest.raises(RegisteredThrottledError):
                await t.reserve("k")
        finally:
            register_error_class(TooManyRequestsError, previous)
        assert exc.value.details == {"retry_after_seconds": 900}

    async def test_an_explicit_class_is_called_with_the_1_3_3_keywords(
        self,
    ) -> None:
        """``exception=`` is built with the two keywords of the 1.3.3 call.

        The consumer's shape from ``tempest-fastapi-sdk`` 1.3.3: an
        ``__init__`` that takes only those two keywords. ``make_error`` would
        call it with ``code=``/``details=`` and fail with ``TypeError``.
        """
        calls: list[dict[str, Any]] = []

        class ConsumerThrottledError(TooManyRequestsError):
            code: str = "OTP_THROTTLED"

            def __init__(
                self,
                message: str | None = None,
                *,
                retry_after_seconds: int | None = None,
            ) -> None:
                calls.append(
                    {"message": message, "retry_after_seconds": retry_after_seconds}
                )
                super().__init__(message, retry_after_seconds=retry_after_seconds)

        t = _throttle(FakeRedis(), max_attempts=1)
        await t.hit("k")
        with pytest.raises(ConsumerThrottledError) as blocked:
            await t.raise_if_blocked(
                "k", message="wait", exception=ConsumerThrottledError
            )
        with pytest.raises(ConsumerThrottledError) as reserved:
            await t.reserve("k", exception=ConsumerThrottledError)

        assert calls == [
            {"message": "wait", "retry_after_seconds": 900},
            {"message": None, "retry_after_seconds": 900},
        ]
        assert blocked.value.code == "OTP_THROTTLED"
        assert blocked.value.message == "wait"
        assert reserved.value.message == ConsumerThrottledError.message
        assert reserved.value.retry_after_seconds == 900
        assert reserved.value.details == {"retry_after_seconds": 900}

    async def test_the_consumer_shape_breaks_under_make_error(self) -> None:
        """Why an explicit class is not built by ``make_error``."""
        from tempest_common.errors import make_error

        class ConsumerThrottledError(TooManyRequestsError):
            def __init__(
                self,
                message: str | None = None,
                *,
                retry_after_seconds: int | None = None,
            ) -> None:
                super().__init__(message, retry_after_seconds=retry_after_seconds)

        with pytest.raises(TypeError):
            make_error(ConsumerThrottledError, details={"retry_after_seconds": 1})

    async def test_returns_status_when_within_budget(self) -> None:
        t = _throttle(FakeRedis(), max_attempts=3)
        await t.hit("k")
        status = await t.raise_if_blocked("k")
        assert isinstance(status, ThrottleStatus)
        assert status.blocked is False


class TestFailOpen:
    async def test_fail_open_allows_on_backend_error(self) -> None:
        t = _throttle(ExplodingRedis(), fail_open=True)
        assert (await t.hit("k")).blocked is False
        assert (await t.status("k")).blocked is False
        await t.reset("k")  # must not raise

    async def test_fail_closed_propagates(self) -> None:
        t = _throttle(ExplodingRedis(), fail_open=False)
        with pytest.raises(RuntimeError):
            await t.hit("k")


class TestTheClientsTheRecipeNames:
    """The recipe promises two concrete clients; run against the real one.

    The dict double above never exercises what actually broke: it is written
    to match the protocol, so it cannot disagree with it. ``fakeredis``
    implements the ``redis-py`` surface — including calling ``expire``'s
    second parameter ``time`` — which is the shape the protocol got wrong
    through v0.262.0.
    """

    async def test_fakeredis_drives_a_full_window(self) -> None:
        """Count, block, expire and reset over the client the docs name."""
        fake_aioredis = pytest.importorskip("fakeredis.aioredis")
        client = fake_aioredis.FakeRedis()
        throttle = AttemptThrottle(
            client,
            max_attempts=2,
            window_seconds=60,
            fail_open=False,
        )

        assert (await throttle.hit("k")).attempts == 1
        second = await throttle.hit("k")
        assert second.attempts == 2
        assert second.blocked is True
        assert second.retry_after_seconds == 60

        with pytest.raises(TooManyRequestsError):
            await throttle.raise_if_blocked("k")

        await throttle.reset("k")
        assert (await throttle.status("k")) == ThrottleStatus(0, False, 0)

    async def test_the_ttl_the_first_failure_set_is_real(self) -> None:
        """``expire`` reached the client, whatever it calls its parameter."""
        fake_aioredis = pytest.importorskip("fakeredis.aioredis")
        client = fake_aioredis.FakeRedis()
        throttle = AttemptThrottle(
            client,
            max_attempts=5,
            window_seconds=900,
            fail_open=False,
        )

        await throttle.hit("k")

        assert await client.ttl("throttle:k") == 900


class _Clock:
    """Hand-driven clock so expiry is tested without sleeping."""

    def __init__(self) -> None:
        self.now: float = 1000.0

    def __call__(self) -> float:
        return self.now


class _ScanCountingDict(dict[str, tuple[int, float | None]]):
    """A counters dict that counts whole-dict scans."""

    def __init__(self) -> None:
        super().__init__()
        self.scans: int = 0

    def items(self) -> Any:
        self.scans += 1
        return super().items()

    def values(self) -> Any:
        self.scans += 1
        return super().values()

    def __iter__(self) -> Any:
        self.scans += 1
        return super().__iter__()


class TestInMemoryThrottleBackend:
    """The bundled process-local backend honours the Redis contract."""

    def test_satisfies_the_protocol(self) -> None:
        """Assignable where the throttle expects a backend."""
        backend: ThrottleBackend = InMemoryThrottleBackend()
        assert backend is not None

    async def test_ttl_contract_absent_unset_and_counting(self) -> None:
        """``-2`` absent, ``-1`` without TTL, seconds rounded up after."""
        clock = _Clock()
        backend = InMemoryThrottleBackend(clock=clock)
        assert await backend.ttl("k") == -2
        assert await backend.get("k") is None
        assert await backend.incr("k") == 1
        assert await backend.ttl("k") == -1
        await backend.expire("k", 60)
        clock.now += 59.5
        assert await backend.ttl("k") == 1
        assert await backend.get("k") == "1"

    async def test_window_expires_on_its_own(self) -> None:
        """Once the TTL passes the key is gone and counting restarts."""
        clock = _Clock()
        throttle = AttemptThrottle(
            InMemoryThrottleBackend(clock=clock),
            max_attempts=2,
            window_seconds=900,
        )
        await throttle.hit("k")
        blocked = await throttle.hit("k")
        assert blocked.blocked is True
        assert blocked.retry_after_seconds == 900

        clock.now += 899
        assert (await throttle.status("k")).blocked is True

        clock.now += 1
        assert await throttle.status("k") == ThrottleStatus(0, False, 0)
        assert (await throttle.hit("k")).attempts == 1

    async def test_expire_on_absent_key_is_a_no_op(self) -> None:
        """Like ``EXPIRE``, a missing key is not created."""
        backend = InMemoryThrottleBackend()
        await backend.expire("missing", 60)
        assert await backend.ttl("missing") == -2

    async def test_delete_and_reset(self) -> None:
        """``reset`` clears the key whether or not it existed."""
        throttle = AttemptThrottle(
            InMemoryThrottleBackend(),
            max_attempts=1,
            window_seconds=60,
        )
        await throttle.reset("never-set")
        await throttle.hit("k")
        with pytest.raises(TooManyRequestsError):
            await throttle.raise_if_blocked("k")
        await throttle.reset("k")
        assert await throttle.status("k") == ThrottleStatus(0, False, 0)

    async def test_expired_entries_are_evicted_on_write(self) -> None:
        """A key nobody touches again does not stay in the dict."""
        clock = _Clock()
        backend = InMemoryThrottleBackend(clock=clock)
        await backend.incr("old")
        await backend.expire("old", 10)
        clock.now += 11
        await backend.incr("new")
        assert "old" not in backend._counters

    async def test_write_does_not_scan_live_keys(self) -> None:
        """
        Cenário: 5 000 chaves vivas criadas por quem não se autentica
        Esperado: um incr não percorre o dict inteiro -- o custo de um
            hit não cresce com as chaves que o atacante cunha
        """
        backend = InMemoryThrottleBackend(clock=_Clock())
        counters = _ScanCountingDict()
        backend._counters = counters
        for index in range(5000):
            await backend.incr(f"login:{index}")
            await backend.expire(f"login:{index}", 900)

        assert counters.scans == 0
        assert len(counters) == 5000

    async def test_every_expired_key_is_evicted_by_later_writes(self) -> None:
        """
        Cenário: 1 000 chaves com janela vencida e uma escrita depois
        Esperado: todas saem do dict, a nova fica
        """
        clock = _Clock()
        backend = InMemoryThrottleBackend(clock=clock)
        for index in range(1000):
            await backend.incr(f"old:{index}")
            await backend.expire(f"old:{index}", 10)
        clock.now += 11
        await backend.incr("new")
        assert set(backend._counters) == {"new"}

    async def test_renewed_ttl_outlives_its_first_deadline(self) -> None:
        """
        Cenário: expire chamado de novo, mais longo, na mesma chave
        Esperado: o primeiro prazo passa e a chave continua viva
        """
        clock = _Clock()
        backend = InMemoryThrottleBackend(clock=clock)
        await backend.incr("k")
        await backend.expire("k", 10)
        await backend.expire("k", 100)
        clock.now += 11
        await backend.incr("other")
        assert await backend.get("k") == "1"
        assert await backend.ttl("k") == 89

    async def test_matches_fakeredis_step_for_step(self) -> None:
        """Same operations, same answers as the client the recipe names."""
        fake_aioredis = pytest.importorskip("fakeredis.aioredis")
        redis = fake_aioredis.FakeRedis(decode_responses=True)
        memory = InMemoryThrottleBackend()
        for backend in (redis, memory):
            assert await backend.ttl("k") == -2
            assert await backend.incr("k") == 1
            assert await backend.ttl("k") == -1
            await backend.expire("k", 900)
            assert await backend.incr("k") == 2
            assert await backend.ttl("k") == 900
            assert await backend.get("k") == "2"
            await backend.delete("k")
            assert await backend.get("k") is None


class TestReserve:
    """``reserve`` counts before the check, so concurrency cannot overrun it."""

    async def test_concurrent_reservations_admit_only_the_budget(self) -> None:
        import asyncio

        throttle = AttemptThrottle(
            InMemoryThrottleBackend(), max_attempts=5, window_seconds=900
        )
        checks: list[int] = []

        async def attempt(index: int) -> None:
            await throttle.reserve("login-ip:1.2.3.4")
            await asyncio.sleep(0.01)
            checks.append(index)

        results = await asyncio.gather(
            *(attempt(i) for i in range(50)), return_exceptions=True
        )
        refused = [r for r in results if isinstance(r, TooManyRequestsError)]
        assert len(checks) == 5
        assert len(refused) == 45

    async def test_release_returns_the_slot(self) -> None:
        throttle = AttemptThrottle(
            InMemoryThrottleBackend(), max_attempts=1, window_seconds=900
        )
        await throttle.reserve("k")
        await throttle.release("k")
        status = await throttle.reserve("k")
        assert status.attempts == 1

    async def test_release_of_an_expired_key_leaves_nothing_behind(self) -> None:
        backend = InMemoryThrottleBackend()
        throttle = AttemptThrottle(backend, max_attempts=1, window_seconds=900)
        await throttle.release("k")
        assert await backend.get("throttle:k") is None

    async def test_release_without_decr_keeps_the_slot_spent(self) -> None:
        throttle = AttemptThrottle(FakeRedis(), max_attempts=1, window_seconds=900)
        await throttle.reserve("k")
        await throttle.release("k")
        with pytest.raises(TooManyRequestsError):
            await throttle.reserve("k")


class TestTooManyRequestsErrorKeywords:
    def test_keyword_form_fills_details_and_the_attribute(self) -> None:
        error = TooManyRequestsError(message="slow", retry_after_seconds=30)

        assert error.message == "slow"
        assert error.details == {"retry_after_seconds": 30}
        assert error.retry_after_seconds == 30
        assert error.code == "TOO_MANY_REQUESTS"

    def test_details_wins_over_the_keyword(self) -> None:
        error = TooManyRequestsError(
            details={"retry_after_seconds": 5}, retry_after_seconds=30
        )

        assert error.details == {"retry_after_seconds": 5}
        assert error.retry_after_seconds == 5

    def test_the_make_error_form_still_works(self) -> None:
        error = TooManyRequestsError("x", code="Y", details={"retry_after_seconds": 7})

        assert (error.message, error.code, error.retry_after_seconds) == ("x", "Y", 7)

    def test_a_non_integer_cooldown_is_not_an_attribute(self) -> None:
        assert TooManyRequestsError().retry_after_seconds is None
        assert (
            TooManyRequestsError(
                details={"retry_after_seconds": True}
            ).retry_after_seconds
            is None
        )
