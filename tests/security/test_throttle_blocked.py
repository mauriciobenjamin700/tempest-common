"""Tests for :meth:`tempest_common.security.AttemptThrottle.blocked`."""

import fakeredis
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from tempest_common.security import (
    AttemptThrottle,
    InMemoryThrottleBackend,
    ThrottleBackend,
    glob_escape,
)


@pytest.fixture(params=["memory", "redis", "redis-decoded"])
def backend(request: pytest.FixtureRequest) -> ThrottleBackend:
    """Return each backend the throttle ships or documents."""
    if request.param == "memory":
        return InMemoryThrottleBackend()
    return fakeredis.FakeAsyncRedis(decode_responses=request.param == "redis-decoded")


async def spend(throttle: AttemptThrottle, key: str, times: int) -> None:
    """Record ``times`` failures for ``key``."""
    for _ in range(times):
        await throttle.hit(key)


async def test_lists_only_the_keys_over_budget(backend: ThrottleBackend) -> None:
    throttle = AttemptThrottle(backend, max_attempts=2, window_seconds=60)
    await spend(throttle, "login:a", 1)
    await spend(throttle, "login:b", 3)

    (blocked,) = await throttle.blocked()

    assert (blocked.key, blocked.attempts, blocked.limit) == ("login:b", 3, 2)
    assert 0 < blocked.retry_after_seconds <= 60


async def test_a_listed_key_is_what_reset_takes(backend: ThrottleBackend) -> None:
    throttle = AttemptThrottle(backend, max_attempts=1, window_seconds=60)
    await spend(throttle, "login:a", 1)

    for item in await throttle.blocked():
        await throttle.reset(item.key)

    assert await throttle.blocked() == []


async def test_the_prefix_and_the_namespace_are_literal(
    backend: ThrottleBackend,
) -> None:
    mine = AttemptThrottle(backend, max_attempts=1, window_seconds=60, namespace="a*")
    other = AttemptThrottle(backend, max_attempts=1, window_seconds=60, namespace="ab")
    for key in ("ip:[::1]", "ip:x", "mfa:1"):
        await spend(mine, key, 1)
    await spend(other, "ip:x", 1)

    assert [k.key for k in await mine.blocked(prefix="ip:")] == ["ip:[::1]", "ip:x"]
    assert [k.key for k in await mine.blocked(prefix="ip:[")] == ["ip:[::1]"]


async def test_max_keys_bounds_the_list(backend: ThrottleBackend) -> None:
    throttle = AttemptThrottle(backend, max_attempts=1, window_seconds=60)
    for number in range(5):
        await spend(throttle, f"k{number}", 1)

    assert len(await throttle.blocked(max_keys=3)) == 3


async def test_an_expired_key_is_not_listed() -> None:
    now = [0.0]
    memory = InMemoryThrottleBackend(clock=lambda: now[0])
    throttle = AttemptThrottle(memory, max_attempts=1, window_seconds=60)
    await spend(throttle, "k", 1)
    now[0] = 61.0

    assert await throttle.blocked() == []


async def test_an_outage_is_raised_even_with_fail_open() -> None:
    server = fakeredis.FakeServer()
    throttle = AttemptThrottle(
        fakeredis.FakeAsyncRedis(server=server), max_attempts=1, window_seconds=60
    )
    server.connected = False

    with pytest.raises(RedisConnectionError):
        await throttle.blocked()


async def test_a_backend_without_scan_iter_says_so() -> None:
    class Minimal:
        """A backend with none of the listing support."""

    throttle = AttemptThrottle(
        Minimal(),  # type: ignore[arg-type]
        max_attempts=1,
        window_seconds=60,
    )

    with pytest.raises(NotImplementedError, match=r"Minimal has no scan_iter\(\)"):
        await throttle.blocked()


def test_process_local() -> None:
    def over(backend: ThrottleBackend) -> bool:
        return AttemptThrottle(backend, max_attempts=1, window_seconds=60).process_local

    assert over(InMemoryThrottleBackend())
    assert not over(fakeredis.FakeAsyncRedis())


def test_glob_escape() -> None:
    assert glob_escape(r"a*b?[c]\d") == r"a\*b\?\[c\]\\d"
