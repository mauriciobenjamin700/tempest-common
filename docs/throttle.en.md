---
description: "Attempt throttle: AttemptThrottle counts failures per key in a fixed window over Redis or InMemoryThrottleBackend, and refuses with TooManyRequestsError (429)."
---

# Attempt throttle

`AttemptThrottle` counts **failures** of an action (login, OTP,
verification code) per a key you choose (`user_id`,
`f"{event}:{ip}"`), in a fixed window, and blocks after
`max_attempts`. Legitimate use is never penalised: only failures count.

## Installation

No extra. The backend is injected: any object with the async verbs
`incr`/`expire`/`ttl`/`get`/`delete` works — `redis.asyncio.Redis`, for
instance — or the bundled `InMemoryThrottleBackend`.

## Complete example

```python
import asyncio

from tempest_common.errors import TooManyRequestsError
from tempest_common.security import (
    AttemptThrottle,
    InMemoryThrottleBackend,
    ThrottleStatus,
    login_throttle_key,
)


async def main() -> None:
    throttle: AttemptThrottle = AttemptThrottle(
        InMemoryThrottleBackend(), max_attempts=2, window_seconds=900
    )
    key: str = login_throttle_key("Ana@Example.com ")
    print(key == login_throttle_key("ana@example.com"))  # True

    first: ThrottleStatus = await throttle.reserve(key)
    print(first.attempts, first.blocked)  # 1 False
    second: ThrottleStatus = await throttle.reserve(key)
    print(second.attempts, second.blocked)  # 2 True
    try:
        await throttle.reserve(key)
    except TooManyRequestsError as exc:
        print(exc.status_code, exc.details)  # 429 {'retry_after_seconds': 900}

    await throttle.reset(key)
    print((await throttle.status(key)).attempts)  # 0


asyncio.run(main())
```

## Reserve before verifying

`raise_if_blocked` → verify → `hit` lets a burst of concurrent requests all
read "not blocked" before any of them is counted. `reserve` takes the slot
with the atomic `INCR` and refuses once the budget is spent; when the
attempt was not a failure, `reset` clears the key or `release` gives back
just that slot.

## The refusal

`reserve` and `raise_if_blocked` raise `TooManyRequestsError` (`429`)
through `make_error`, with `retry_after_seconds` in `details`. There is no
HTTP response here to carry a `Retry-After` header: a web layer that
registers its own class reads the value from `details`. Pass `exception=`
a subclass with its own `code` (`LOGIN_THROTTLED`) so the client can tell
this refusal from any other `429`.

!!! info "The `exception=` contract"
    With the default (`TooManyRequestsError`), the refusal goes through
    `make_error`, and the class a web layer registered is the one raised. A
    class passed as `exception=` is called directly, as
    `exception(message=message, retry_after_seconds=n)`: the call
    `tempest-fastapi-sdk` 1.3.3 made, so a subclass whose `__init__` takes
    only `(message=None, *, retry_after_seconds=None)` keeps working.
    `TooManyRequestsError` accepts that form, and keeps the value in
    `details["retry_after_seconds"]` and in the `retry_after_seconds`
    attribute.

With `fail_open=True` (the default), a backend error becomes "allowed"
instead of locking everyone out during a cache outage.

!!! warning "The in-memory backend is per process"
    Each worker keeps its own dict, so the real bound is
    `max_attempts * workers`. More than one process needs a shared backend
    (Redis).

`InMemoryThrottleBackend` keeps the deadlines in a heap: each `incr` pops
only the expired keys, without walking the live ones. A fresh key per
anonymous request (a made-up e-mail per attempt) does not make another
key's `hit` more expensive — a write costs `O(log n)`, not `O(n)`.

## See who is blocked

`blocked()` lists the keys with no budget left, longest wait first. The key it
lists is the one `reset` takes:

```python
import asyncio

from tempest_common.security import (
    AttemptThrottle,
    BlockedKey,
    InMemoryThrottleBackend,
)


async def main() -> None:
    throttle: AttemptThrottle = AttemptThrottle(
        InMemoryThrottleBackend(), max_attempts=1, window_seconds=900
    )
    await throttle.hit("login-ip:203.0.113.7")

    blocked: list[BlockedKey] = await throttle.blocked(prefix="login-ip:")
    print(blocked[0].key, blocked[0].retry_after_seconds)
    # login-ip:203.0.113.7 900

    await throttle.reset(blocked[0].key)
    print(await throttle.blocked())  # []


asyncio.run(main())
```

- It walks the keys of the namespace (`SCAN` on Redis): made for an operator's
  screen, not for the path of a request.
- `prefix` keeps apart two throttles with the same `namespace` on one Redis.
- A backend error is raised even with `fail_open=True`: an empty list during an
  outage would say nobody is blocked.
- A backend without `scan_iter` raises `NotImplementedError`.
- `process_local` tells whether the count is this process's only.

## Recap

- `AttemptThrottle(backend, max_attempts=, window_seconds=)`.
- `reserve` before verifying; `reset` on success.
- `TooManyRequestsError` with `details["retry_after_seconds"]`.
- `login_throttle_key` normalizes and hashes the e-mail.
