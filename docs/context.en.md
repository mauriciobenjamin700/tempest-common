---
description: "The request-id ContextVar: how to set, read and clear it, and why the SDK and the HTTP client need the same object."
---

# Context

`request_id_ctx` is a `ContextVar` holding the correlation id of the request
being served. Each `asyncio` task sees its own value.

## Set, read, clear

```python
import asyncio

from tempest_common.context import clear_request_id, get_request_id, set_request_id


async def handle(request_id: str) -> str | None:
    token = set_request_id(request_id)
    try:
        await asyncio.sleep(0)
        return get_request_id()
    finally:
        clear_request_id(token)


async def main() -> None:
    print(await asyncio.gather(handle("req-a"), handle("req-b")))  # ['req-a', 'req-b']
    print(get_request_id())  # None


asyncio.run(main())
```

The two requests ran together and each one read its own id. Outside them,
`get_request_id()` returns `None`.

## Who writes and who reads

- **Writes:** the web layer. In `tempest-fastapi-sdk` it is
  `RequestIDMiddleware`; in a Django project, a middleware of yours calling
  `set_request_id` and `clear_request_id`.
- **Reads:** the [`HTTPClient`](http.md), which forwards the id in the
  `X-Request-ID` header of outbound calls, and the SDK's log formatter.

!!! danger "One object"
    Writer and reader must see the **same** `ContextVar`.
    `tempest-fastapi-sdk` re-exports this object as
    `tempest_fastapi_sdk.core.context`; do not create another `ContextVar`
    for the same purpose.

## Recap

- `set_request_id` returns a token; `clear_request_id(token)` restores.
- `get_request_id()` is `None` outside a request.
