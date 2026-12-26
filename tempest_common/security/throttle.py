"""Backend-agnostic fixed-window attempt throttle.

A programmatic counter for "N failed attempts per window per key, then block"
flows — login, OTP, password-reset and security-code verification. Distinct
from a blanket per-IP HTTP limiter (such as ``tempest-fastapi-sdk``'s
``RateLimitMiddleware``): this throttles a specific domain action keyed by
whatever you choose (``f"{event_id}:{ip}"``, ``user_id``, …) and only counts
*failures*, so legitimate use is never penalised.

The backend is injected — anything implementing the async Redis verbs
``incr``/``expire``/``ttl``/``get``/``delete`` works (e.g.
``redis.asyncio.Redis``), plus the bundled
:class:`InMemoryThrottleBackend` for a single process and for tests. When
the backend raises and ``fail_open`` is ``True`` (default), the throttle
degrades to "allow" rather than locking users out on a cache outage.

Count **before** verifying. A read-then-count sequence
(``raise_if_blocked`` → verify → ``hit``) lets a burst of concurrent
requests all read "not blocked" before any of them is counted, so every one
of them runs the check whatever ``max_attempts`` says. :meth:`AttemptThrottle.reserve`
takes the slot atomically (``INCR``) and refuses once the budget is spent;
:meth:`AttemptThrottle.release` gives the slot back when the attempt turns
out not to be a failure.

The refusal is :class:`~tempest_common.errors.TooManyRequestsError` (or the
subclass passed as ``exception=``), built through
:func:`tempest_common.errors.make_error` with ``retry_after_seconds`` in
``details``: there is no response here to carry a ``Retry-After`` header, so
a web layer that registers its own class reads it from there.

Copied from ``tempest_fastapi_sdk.utils.throttle`` (1.3.3) with the same
public names. No extra: the Redis client is the caller's, injected.

Example:
    throttle = AttemptThrottle(redis, max_attempts=5, window_seconds=900)
    await throttle.reserve(key)                   # 429 once over budget
    if not await verify(code):
        raise InvalidCodeError()                  # the slot stays spent
    await throttle.reset(key)                     # success clears it
"""

from __future__ import annotations

import hashlib
import heapq
import math
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol, cast

from tempest_common.errors.base import TooManyRequestsError
from tempest_common.errors.factories import make_error


class ThrottleBackend(Protocol):
    """Minimal async key-value contract a throttle backend must satisfy.

    Matches the relevant subset of ``redis.asyncio.Redis``.
    """

    def incr(self, name: str, /) -> Awaitable[int]:
        """Atomically increment ``name`` and return the new value.

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).
                Positional-only: ``redis-py`` is free to call it whatever
                it likes.

        Returns:
            Awaitable[int]: Resolves to the current attempt count.
        """

    def expire(self, name: str, seconds: int, /) -> Awaitable[object]:
        """Set a TTL (seconds) on ``name``.

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).
            seconds (int): Window length in seconds. Positional-only
                because ``redis.asyncio.Redis.expire`` calls this
                parameter ``time``.

        Returns:
            Awaitable[object]: Resolves once the backend call completes.
                The result is discarded, so any return type is accepted —
                ``redis-py`` resolves ``bool``.
        """

    def ttl(self, name: str, /) -> Awaitable[int]:
        """Return remaining TTL in seconds (``-1``/``-2`` when unset).

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).

        Returns:
            Awaitable[int]: Resolves to the remaining TTL in seconds.
        """

    def get(self, name: str, /) -> Awaitable[str | bytes | None]:
        """Return the value at ``name`` (``None`` when absent).

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).

        Returns:
            Awaitable[str | bytes | None]: Resolves to the stored counter
                as text, or ``None`` when the key is absent. Both halves
                matter: a client with ``decode_responses=True`` resolves
                ``str``, one without resolves ``bytes``.
        """

    def delete(self, name: str, /) -> Awaitable[object]:
        """Delete ``name``.

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).
                Positional-only because ``redis.asyncio.Redis.delete``
                takes ``*names``, which no keyword call can reach.

        Returns:
            Awaitable[object]: Resolves once the backend call completes.
                The result is discarded, so any return type is accepted —
                ``redis-py`` resolves ``int``.
        """


@dataclass(frozen=True)
class ThrottleStatus:
    """Outcome of a throttle query.

    Attributes:
        attempts (int): Failures recorded in the current window.
        blocked (bool): Whether the attempt budget is exhausted.
        retry_after_seconds (int): Seconds until the window resets.
            ``0`` when not blocked.
    """

    attempts: int
    blocked: bool
    retry_after_seconds: int


@dataclass(frozen=True)
class BlockedKey:
    """A key whose budget is spent, as :meth:`AttemptThrottle.blocked` lists it.

    Attributes:
        key (str): The domain key, the one :meth:`AttemptThrottle.reset` takes.
        attempts (int): Attempts counted in the current window.
        limit (int): The budget it ran out of.
        retry_after_seconds (int): Seconds until the window resets.
    """

    key: str
    attempts: int
    limit: int
    retry_after_seconds: int


_GLOB_SPECIAL: re.Pattern[str] = re.compile(r"([\\*?\[\]])")
"""Characters a Redis ``MATCH`` pattern reads as more than themselves."""


def glob_escape(text: str) -> str:
    """Escape ``text`` so a Redis ``MATCH`` pattern matches it literally.

    Args:
        text (str): A key or a part of one.

    Returns:
        str: The escaped text.
    """
    return _GLOB_SPECIAL.sub(r"\\\1", text)


class AttemptThrottle:
    """Fixed-window failure counter over an injected async KV backend."""

    def __init__(
        self,
        backend: ThrottleBackend,
        *,
        max_attempts: int,
        window_seconds: int,
        namespace: str = "throttle",
        fail_open: bool = True,
    ) -> None:
        """Initialize the throttle.

        Args:
            backend (ThrottleBackend): Async KV store (e.g.
                ``redis.asyncio.Redis``).
            max_attempts (int): Failures allowed before a key is
                blocked. Must be ``>= 1``.
            window_seconds (int): Sliding window length (also the TTL
                applied on the first failure). Must be ``> 0``.
            namespace (str): Key prefix so multiple throttles can share
                a backend without colliding.
            fail_open (bool): When ``True`` (default), backend errors
                degrade to "allowed" instead of raising — a cache
                outage must not lock every user out.

        Raises:
            ValueError: If ``max_attempts < 1`` or ``window_seconds <= 0``.
        """
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        self._backend: ThrottleBackend = backend
        self.max_attempts: int = max_attempts
        self.window_seconds: int = window_seconds
        self._namespace: str = namespace
        self._fail_open: bool = fail_open

    def _key(self, key: str) -> str:
        """Return the namespaced backend key for ``key``."""
        return f"{self._namespace}:{key}"

    def _status(self, attempts: int, ttl: int) -> ThrottleStatus:
        """Build a :class:`ThrottleStatus` from a count and TTL."""
        blocked = attempts >= self.max_attempts
        retry = ttl if ttl and ttl > 0 else self.window_seconds
        return ThrottleStatus(
            attempts=attempts,
            blocked=blocked,
            retry_after_seconds=retry if blocked else 0,
        )

    async def status(self, key: str) -> ThrottleStatus:
        """Read the current status for ``key`` without mutating it.

        Args:
            key (str): The domain key (e.g. ``f"{event_id}:{ip}"``).

        Returns:
            ThrottleStatus: Current attempts / blocked state. On a
                backend error with ``fail_open`` set, an empty,
                unblocked status.
        """
        try:
            raw = await self._backend.get(self._key(key))
            attempts = int(raw) if raw is not None else 0
            ttl = await self._backend.ttl(self._key(key)) if attempts else 0
        except Exception:
            if self._fail_open:
                return ThrottleStatus(0, False, 0)
            raise
        return self._status(attempts, ttl)

    async def hit(self, key: str) -> ThrottleStatus:
        """Record one failure for ``key`` and return the new status.

        Increments the counter and, on the first failure of a window,
        applies the TTL so the window expires on its own.

        Args:
            key (str): The domain key.

        Returns:
            ThrottleStatus: Status after the increment. On a backend
                error with ``fail_open`` set, an empty, unblocked status.
        """
        try:
            attempts = await self._backend.incr(self._key(key))
            if attempts == 1:
                await self._backend.expire(self._key(key), self.window_seconds)
            ttl = await self._backend.ttl(self._key(key))
        except Exception:
            if self._fail_open:
                return ThrottleStatus(0, False, 0)
            raise
        return self._status(attempts, ttl)

    async def reset(self, key: str) -> None:
        """Clear the counter for ``key`` (e.g. after a success).

        Args:
            key (str): The domain key.
        """
        try:
            await self._backend.delete(self._key(key))
        except Exception:
            if not self._fail_open:
                raise

    @property
    def process_local(self) -> bool:
        """Whether the counters live in this process only.

        Returns:
            bool: ``True`` over :class:`InMemoryThrottleBackend`, where
            another worker keeps counters of its own.
        """
        return isinstance(self._backend, InMemoryThrottleBackend)

    async def blocked(
        self, *, prefix: str = "", max_keys: int = 500
    ) -> list[BlockedKey]:
        """List the keys whose budget is spent.

        Walks the backend's keys with ``scan_iter`` (``redis.asyncio.Redis``
        and :class:`InMemoryThrottleBackend` have it) and reads each one, so
        the cost grows with the keys under the namespace: it is meant for an
        operator's screen, not for the path of a request.

        Unlike :meth:`status`, a backend error is raised even with
        ``fail_open``: an empty list during an outage would read as "nobody
        is blocked".

        Args:
            prefix (str): Only keys that start with it. Two throttles with
                the same namespace on one Redis see each other's keys, and
                this keeps them apart (``"login:"``, ``"mfa:"``).
            max_keys (int): Stop after this many blocked keys.

        Returns:
            list[BlockedKey]: The blocked keys, the longest wait first.

        Raises:
            NotImplementedError: When the backend has no ``scan_iter``.
        """
        scan = getattr(self._backend, "scan_iter", None)
        if scan is None:
            raise NotImplementedError(
                f"{type(self._backend).__name__} has no scan_iter(), so its "
                "blocked keys cannot be listed"
            )
        start = self._key("")
        names = cast("Callable[..., AsyncIterator[str | bytes]]", scan)(
            match=f"{glob_escape(self._key(prefix))}*"
        )
        found: dict[str, BlockedKey] = {}
        async for raw_name in names:
            name = raw_name.decode() if isinstance(raw_name, bytes) else raw_name
            try:
                attempts = int(await self._backend.get(name) or 0)
            except ValueError:
                continue
            if attempts < self.max_attempts:
                continue
            status = self._status(attempts, await self._backend.ttl(name))
            key = name.removeprefix(start)
            found[key] = BlockedKey(
                key=key,
                attempts=attempts,
                limit=self.max_attempts,
                retry_after_seconds=status.retry_after_seconds,
            )
            if len(found) >= max_keys:
                break
        return sorted(
            found.values(), key=lambda item: (-item.retry_after_seconds, item.key)
        )

    async def reserve(
        self,
        key: str,
        *,
        message: str | None = None,
        exception: type[TooManyRequestsError] = TooManyRequestsError,
    ) -> ThrottleStatus:
        """Take one attempt from ``key``'s budget before verifying it.

        The increment is the check: the backend's atomic ``INCR`` hands each
        concurrent caller a distinct count, so at most ``max_attempts``
        callers per window get past this line however many arrive at once.
        Use it instead of :meth:`raise_if_blocked` followed by a later
        :meth:`hit`, which only bounds *sequential* attempts.

        The reserved slot stays spent when the attempt fails. When it turns
        out not to be a failure (a successful login), either clear the key
        with :meth:`reset` or give back just this slot with :meth:`release`.
        A refused reservation is counted too, so a key that keeps trying
        while blocked stays blocked until the window ends.

        Args:
            key (str): The domain key.
            message (str | None): Optional override for the 429 message.
            exception (type[TooManyRequestsError]): The class to raise.
                The default goes through
                :func:`~tempest_common.errors.make_error`; any other class
                is built as ``exception(message=message,
                retry_after_seconds=n)`` (see :func:`_refusal`).

        Returns:
            ThrottleStatus: The status after the reservation, when it fits
            the budget. On a backend error with ``fail_open`` set, an empty,
            unblocked status.

        Raises:
            TooManyRequestsError: When the reservation exceeds
                ``max_attempts``; ``details["retry_after_seconds"]``
                carries the cooldown.
        """
        current = await self.hit(key)
        if current.attempts > self.max_attempts:
            raise _refusal(exception, message, current.retry_after_seconds)
        return current

    async def release(self, key: str) -> None:
        """Give back one slot taken by :meth:`reserve`.

        Decrements the counter when the backend offers ``decr`` (Redis and
        :class:`InMemoryThrottleBackend` do). A counter that reaches zero, or
        a key that expired in between, is deleted rather than left behind
        without a TTL. A backend without ``decr`` keeps the slot spent,
        which errs towards throttling.

        Args:
            key (str): The domain key.
        """
        decr = getattr(self._backend, "decr", None)
        if decr is None:
            return
        try:
            remaining = await cast("Callable[[str], Awaitable[int]]", decr)(
                self._key(key)
            )
            if remaining <= 0:
                await self._backend.delete(self._key(key))
        except Exception:
            if not self._fail_open:
                raise

    async def raise_if_blocked(
        self,
        key: str,
        *,
        message: str | None = None,
        exception: type[TooManyRequestsError] = TooManyRequestsError,
    ) -> ThrottleStatus:
        """Raise :class:`~tempest_common.errors.TooManyRequestsError` when blocked.

        Args:
            key (str): The domain key.
            message (str | None): Optional override for the 429 message.
            exception (type[TooManyRequestsError]): The class to raise.
                The default goes through
                :func:`~tempest_common.errors.make_error`; any other class
                is built as ``exception(message=message,
                retry_after_seconds=n)`` (see :func:`_refusal`) — a
                subclass carrying its own ``code`` (``LOGIN_THROTTLED``)
                keeps the status and the cooldown and lets the client tell
                this refusal from any other 429.

        This only **reads** the counter. Paired with a :meth:`hit` after a
        slow verification it does not bound concurrent attempts; use
        :meth:`reserve` for that.

        Returns:
            ThrottleStatus: The (unblocked) status when within budget.

        Raises:
            TooManyRequestsError: When the attempt budget for ``key`` is
                exhausted; ``details["retry_after_seconds"]`` carries the
                cooldown.
        """
        current = await self.status(key)
        if current.blocked:
            raise _refusal(exception, message, current.retry_after_seconds)
        return current


def _refusal(
    exception: type[TooManyRequestsError],
    message: str | None,
    retry_after_seconds: int,
) -> TooManyRequestsError:
    """Build the error a blocked :class:`AttemptThrottle` raises.

    With the default class the error goes through
    :func:`~tempest_common.errors.make_error`, so a web layer's registered
    subclass comes back, with the cooldown in ``details``. A class the
    caller named in ``exception=`` is called directly, as
    ``exception(message=message, retry_after_seconds=n)``: the call
    ``tempest-fastapi-sdk`` 1.3.3 made, so a subclass whose ``__init__``
    takes only ``(message=None, *, retry_after_seconds=None)`` keeps
    working. :class:`~tempest_common.errors.TooManyRequestsError` itself
    accepts that form.

    Args:
        exception (type[TooManyRequestsError]): The class to raise.
        message (str | None): The 429 message; ``None`` keeps the class's.
        retry_after_seconds (int): Seconds until the window resets.

    Returns:
        TooManyRequestsError: The error to raise.
    """
    if exception is TooManyRequestsError:
        return make_error(
            TooManyRequestsError,
            message,
            details={"retry_after_seconds": retry_after_seconds},
        )
    return exception(message=message, retry_after_seconds=retry_after_seconds)


def login_throttle_key(identifier: str) -> str:
    """Return the per-identifier login throttle key for ``identifier``.

    ``"login:<sha256 of the stripped, lowercased identifier>"`` — hashed so
    the throttle backend (often a shared Redis) never stores the address,
    and normalized so ``Root@Example.com`` and ``root@example.com`` spend
    one budget. Shared by ``tempest-fastapi-sdk``'s ``POST /auth/login`` and
    ``POST /admin/login``, which is what keeps the two from drifting into
    two key shapes.

    Args:
        identifier (str): The submitted login identifier (an e-mail).

    Returns:
        str: The throttle key.
    """
    digest = hashlib.sha256(identifier.strip().lower().encode("utf-8")).hexdigest()
    return f"login:{digest}"


class InMemoryThrottleBackend:
    """Process-local :class:`ThrottleBackend` — no Redis, no network.

    Holds one ``(count, expires_at)`` pair per key in a dict and serves the
    five async verbs :class:`AttemptThrottle` calls, with the same return
    contract Redis has: ``ttl`` answers ``-2`` for an absent key and ``-1``
    for one carrying no TTL.

    !!! warning "The counter lives in the process that served the request."
        Two workers each keep their own dict, so the budget an account
        can reach is ``max_attempts * workers``: the bound holds per
        worker, not per account. Anything served by more than one
        process (``uvicorn --workers``, gunicorn, more than one pod) needs a
        shared backend; pass the Redis client to
        :class:`AttemptThrottle` there. Correct for a single-process
        deployment, a dev server, and tests.

    Every ``incr`` first drops the entries whose TTL already passed, so the
    dict stays bounded by the keys touched inside one window and a key
    nobody touches again does not live as long as the process. The
    deadlines sit in a min-heap, so that sweep pops only the expired ones
    and never walks the live keys: a write costs ``O(log n)`` however many
    keys anonymous callers have minted in the window, instead of a scan
    of every one of them.

    Example:
        >>> backend = InMemoryThrottleBackend()
        >>> throttle = AttemptThrottle(backend, max_attempts=5, window_seconds=900)
        >>> await throttle.hit("mfa:user-id")
        ThrottleStatus(attempts=1, blocked=False, retry_after_seconds=0)
    """

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        """Initialize an empty backend.

        Args:
            clock (Callable[[], float]): Zero-argument callable returning
                the current time in seconds. Defaults to
                :func:`time.monotonic`.
        """
        self._clock: Callable[[], float] = clock
        self._counters: dict[str, tuple[int, float | None]] = {}
        self._deadlines: list[tuple[float, str]] = []

    def _live(self, name: str) -> tuple[int, float | None] | None:
        """Return the entry for ``name``, evicting it once its TTL passed.

        Args:
            name (str): The backend key to read.

        Returns:
            tuple[int, float | None] | None: The ``(count, expires_at)``
            pair still alive under ``name``, or ``None`` when the key is
            absent or expired. ``expires_at`` is ``None`` when no TTL was
            set, which is the Redis ``-1`` case.
        """
        entry = self._counters.get(name)
        if entry is None:
            return None
        expires_at = entry[1]
        if expires_at is not None and expires_at <= self._clock():
            del self._counters[name]
            return None
        return entry

    def _evict_expired(self) -> None:
        """Drop every entry whose TTL already passed.

        Runs on the write path only: a key that stops being touched would
        otherwise stay in the dict for the life of the process. Pops the
        due deadlines off the heap instead of scanning the dict, so live
        keys cost nothing here. A popped deadline whose key has since been
        deleted, recreated or given a later TTL is stale and only dropped
        from the heap; the entry goes only when its **current** deadline
        has passed.
        """
        now = self._clock()
        deadlines = self._deadlines
        while deadlines and deadlines[0][0] <= now:
            _, name = heapq.heappop(deadlines)
            entry = self._counters.get(name)
            if entry is not None and entry[1] is not None and entry[1] <= now:
                del self._counters[name]

    async def incr(self, name: str, /) -> int:
        """Atomically increment ``name`` and return the new count.

        The first increment of a window creates the key with no TTL, exactly
        like Redis ``INCR`` — the caller is the one that follows up with
        :meth:`expire`.

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).

        Returns:
            int: The attempt count after the increment.
        """
        self._evict_expired()
        entry = self._live(name)
        count = (entry[0] if entry is not None else 0) + 1
        self._counters[name] = (count, entry[1] if entry is not None else None)
        return count

    async def decr(self, name: str, /) -> int:
        """Decrement ``name`` and return the new count, like Redis ``DECR``.

        An absent or expired key starts from zero, so the result is ``-1``
        with no TTL, exactly as Redis answers; :meth:`AttemptThrottle.release`
        deletes such a key.

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).

        Returns:
            int: The attempt count after the decrement.
        """
        entry = self._live(name)
        count = (entry[0] if entry is not None else 0) - 1
        self._counters[name] = (count, entry[1] if entry is not None else None)
        return count

    async def expire(self, name: str, seconds: int, /) -> None:
        """Set a TTL (seconds) on ``name``.

        A key that is absent or already expired is left absent, which is
        what ``EXPIRE`` does.

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).
            seconds (int): Window length in seconds.
        """
        entry = self._live(name)
        if entry is None:
            return
        expires_at = self._clock() + seconds
        self._counters[name] = (entry[0], expires_at)
        heapq.heappush(self._deadlines, (expires_at, name))

    async def ttl(self, name: str, /) -> int:
        """Return remaining TTL in seconds (``-1``/``-2`` when unset).

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).

        Returns:
            int: ``-2`` when the key is absent, ``-1`` when it carries no
            TTL, and otherwise the seconds left, rounded **up** — a key
            that is still alive never answers ``0``, which the throttle
            reads as "no TTL" and would replace with the full window.
        """
        entry = self._live(name)
        if entry is None:
            return -2
        expires_at = entry[1]
        if expires_at is None:
            return -1
        return math.ceil(expires_at - self._clock())

    async def get(self, name: str, /) -> str | bytes | None:
        """Return the counter at ``name`` as text.

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).

        Returns:
            str | bytes | None: The attempt count as a decimal string, or
            ``None`` when the key is absent or expired. The throttle only
            ever parses it as an ``int``.
        """
        entry = self._live(name)
        if entry is None:
            return None
        return str(entry[0])

    async def delete(self, name: str, /) -> None:
        """Delete ``name``, whether or not it was there.

        Args:
            name (str): Identifier being throttled (an IP, a user, an email).
        """
        self._counters.pop(name, None)

    async def scan_iter(self, match: str | None = None) -> AsyncIterator[str]:
        """Yield the live keys, like ``redis.asyncio.Redis.scan_iter``.

        Args:
            match (str | None): Pattern the key must match, in Redis's
                syntax: ``*``, ``?``, ``[...]`` and ``\\`` to escape.
                ``None`` yields every key.

        Yields:
            str: A key. The list is taken when the iteration starts, so
            deleting while iterating is safe.
        """
        pattern = None if match is None else _glob_pattern(match)
        for name in list(self._counters):
            if pattern is not None and pattern.fullmatch(name) is None:
                continue
            if self._live(name) is not None:
                yield name


def _glob_pattern(match: str) -> re.Pattern[str]:
    """Translate a Redis ``MATCH`` pattern to a regular expression.

    ``fnmatch`` does not serve: it has no backslash escape.

    Args:
        match (str): The Redis pattern.

    Returns:
        re.Pattern[str]: The equivalent expression.
    """
    parts: list[str] = []
    for token in re.findall(r"\\.|\[[^\]]*\]|.", match, flags=re.DOTALL):
        if token == "*":
            parts.append(".*")
        elif token == "?":
            parts.append(".")
        elif len(token) > 1 and token[0] == "[":
            parts.append(token)
        else:
            parts.append(re.escape(token[-1]))
    return re.compile("".join(parts), flags=re.DOTALL)


__all__: list[str] = [
    "AttemptThrottle",
    "BlockedKey",
    "InMemoryThrottleBackend",
    "ThrottleBackend",
    "ThrottleStatus",
    "glob_escape",
    "login_throttle_key",
]
