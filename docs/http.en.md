---
description: "HTTPClient with retries, circuit breaker and X-Request-ID; RetryPolicy and async_retry; the SSRF egress guard; and form_encode for form-encoded APIs."
---

# HTTP

Four pieces for talking to the outside world, and one for answering it:

1. `HTTPClient` — `httpx.AsyncClient` with retries, a circuit breaker and
   `X-Request-ID`.
2. `RetryPolicy` + `async_retry` — the backoff, for any `async def`.
3. `pin_public_address` / `is_public_address` — refuse destinations inside
   the server's own network (SSRF).
4. `form_encode` — a nested body for an API that only takes forms.
5. `is_not_modified`, `if_range_allows` and `resolve_byte_range` — decide
   between `200`, `206`, `304` and `416` when serving a file.

## `HTTPClient`

The example uses `httpx.MockTransport` to run without a network: the fake
server answers `503` twice and `200` on the third try.

```python
import asyncio

import httpx

from tempest_common.context import clear_request_id, set_request_id
from tempest_common.http import HTTPClient, RetryPolicy

attempts: list[int] = []


def handler(request: httpx.Request) -> httpx.Response:
    attempts.append(1)
    if len(attempts) < 3:
        return httpx.Response(503)
    return httpx.Response(200, json={"request_id": request.headers.get("X-Request-ID")})


async def main() -> None:
    token = set_request_id("req-42")
    try:
        async with HTTPClient(
            base_url="https://api.example.test",
            retry_policy=RetryPolicy(max_attempts=3, backoff_initial_seconds=0.01),
            transport=httpx.MockTransport(handler),
        ) as client:
            response: httpx.Response = await client.get("/orders")
    finally:
        clear_request_id(token)
    print(response.status_code, len(attempts))  # 200 3
    print(response.json())  # {'request_id': 'req-42'}


asyncio.run(main())
```

- The client tried three times, with backoff, and returned the `200`.
- The `X-Request-ID` header carried the id from the [context](context.md).
- After `failure_threshold` consecutive failures on a host (default `5`),
  the circuit opens and calls raise `CircuitOpenError` until
  `recovery_seconds` pass.

!!! tip "It only repeats what is safe to repeat"
    A body consumed on the first attempt (a file object, a generator) is
    not retried; `bytes`, `str`, `json` and `data` are.

## `RetryPolicy` and `async_retry`

```python
import asyncio

from tempest_common.http import RetryPolicy, async_retry

calls: list[int] = []


@async_retry(RetryPolicy(max_attempts=4, backoff_initial_seconds=0.01), (ConnectionError,))
async def connect(url: str) -> str:
    calls.append(1)
    if len(calls) < 3:
        raise ConnectionError(f"{url} is down")
    return "connected"


async def main() -> None:
    print(await connect("amqp://broker"), len(calls))  # connected 3


asyncio.run(main())
```

Each retry writes a `WARNING`; when the budget runs out, an `ERROR`, and the
**last** exception propagates as is. `logger=` takes a `logging.Logger` or
any object with `warning` and `error` (the SDK's `LogUtils`, for instance).

| Field | Default |
| --- | --- |
| `max_attempts` | `3` |
| `backoff_initial_seconds` | `0.5` |
| `backoff_max_seconds` | `8.0` |
| `retry_on_read_timeout` | `True` |

## Egress: the SSRF guard

When the URL comes from someone else (a registered webhook, a page the RAG
fetches), the destination may be `127.0.0.1` or the cloud metadata endpoint.

```python
import asyncio
from collections.abc import Sequence

from tempest_common.http import NonPublicAddressError, is_public_address, pin_public_address


async def fake_dns(host: str) -> Sequence[str]:
    return {"api.example.test": ["93.184.216.34"], "rebind.test": ["10.0.0.5"]}[host]


async def main() -> None:
    print(is_public_address("169.254.169.254"))  # False
    print(is_public_address("::ffff:127.0.0.1"))  # False
    print(await pin_public_address("api.example.test", fake_dns))  # 93.184.216.34
    try:
        await pin_public_address("rebind.test", fake_dns)
    except NonPublicAddressError as error:
        print(error, error.literal)  # non-public destination 'rebind.test' False


asyncio.run(main())
```

- `is_public_address` refuses loopback, private networks, link-local, CGNAT,
  multicast, the IPv6 forms that carry an internal IPv4 and every IPv6 outside
  `2000::/3`.
- `pin_public_address` resolves the name **once**, requires **every**
  address of the answer to be public and returns the IP to connect to — a
  DNS answer that changes after the check never reaches the connection.
- In production, pass `system_resolver` as the resolver.

## Form body: `form_encode`

Stripe (among other APIs) takes writes as
`application/x-www-form-urlencoded`, with nested objects in bracket
notation. `form_encode` flattens the dict:

```python
from decimal import Decimal

from tempest_common.http import form_encode

fields: dict[str, str] = form_encode(
    {
        "amount": Decimal("10.50"),
        "metadata": {"user_id": 42},
        "items": [{"price": "price_123", "quantity": 2}],
        "paid": True,
        "note": None,
    }
)
for name, value in fields.items():
    print(name, value)
```

```text
amount 10.50
metadata[user_id] 42
items[0][price] price_123
items[0][quantity] 2
paid true
```

- Pass the result as `data=` to `HTTPClient` or `httpx`.
- `None` is **dropped** instead of becoming `""`: on these APIs an empty
  string clears the field. `0` and `""` are sent.
- A boolean becomes `true`/`false`, an `Enum` its value, a date ISO 8601,
  and `Decimal` keeps its exact text.

## Serving a file: `304`, `206` and `416`

A route that delivers a file gets `If-None-Match`, `If-Modified-Since`,
`Range` and `If-Range` from the browser. These functions decide the answer
from the header values, with no request object:

```python
from datetime import UTC, datetime

from tempest_common.http import (
    RangeNotSatisfiableError,
    format_http_date,
    if_range_allows,
    is_not_modified,
    resolve_byte_range,
)

SIZE: int = 1000
ETAG: str = '"v7"'
MODIFIED: datetime = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def answer(headers: dict[str, str]) -> str:
    if is_not_modified(
        if_none_match=headers.get("if-none-match"),
        if_modified_since=headers.get("if-modified-since"),
        etag=ETAG,
        last_modified=MODIFIED,
    ):
        return "304"
    if not if_range_allows(headers.get("if-range"), etag=ETAG, last_modified=MODIFIED):
        return "200"
    try:
        part = resolve_byte_range(headers.get("range"), SIZE)
    except RangeNotSatisfiableError as error:
        return f"416 {error.content_range()}"
    return "200" if part is None else f"206 {part.content_range()}"


print(format_http_date(MODIFIED))  # Thu, 01 Jan 2026 12:00:00 GMT
print(answer({"if-none-match": '"v7"'}))  # 304
print(answer({"range": "bytes=900-"}))  # 206 bytes 900-999/1000
print(answer({"range": "bytes=900-", "if-range": '"v6"'}))  # 200
print(answer({"range": "bytes=5000-"}))  # 416 bytes */1000
print(answer({"range": "bytes=0-9,20-29"}))  # 200
```

- `If-None-Match`, when sent, decides alone; the date only counts without it.
- An `If-Range` that does not match returns the whole file: a resumed
  download never mixes bytes of two versions.
- Several ranges in one `Range` return the whole file, which RFC 9110
  allows.

## Recap

- `HTTPClient` for HTTP calls with retries and the request id.
- `async_retry` to retry any coroutine.
- `pin_public_address` before connecting to a URL you did not choose.
- `form_encode` in `data=` when the API only takes forms.
- `is_not_modified` and `resolve_byte_range` when serving a file.
