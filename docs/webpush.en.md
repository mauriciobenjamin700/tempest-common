---
description: "VAPID-signed Web Push notifications with no web framework: WebPushDispatcher sends to one browser or to many, tells a dead subscription from a passing failure and refuses internal endpoints."
---

# Web Push

A browser that accepts notifications hands over a **subscription**: an
address at its push service (Google, Mozilla, Apple, Microsoft) and two keys.
To notify it, the server encrypts the message with those keys, signs the
request with the VAPID key and sends a `POST` to the address.
`WebPushDispatcher` does that and says which subscriptions to delete.

## Installation

```bash
uv add "tempest-common[webpush]"  # pywebpush + cryptography
```

The schemas do not need the extra; it is imported by the first send.

## The VAPID keys

Generate the pair once and use the same one in every deploy. The extra brings
the command:

```bash
vapid --gen                    # private_key.pem and public_key.pem
vapid --applicationServerKey   # the public key the browser receives
```

`vapid_private_key` takes the **path** of `private_key.pem`, or the key in
base64url. The text of the PEM is not accepted.

## Complete example

```python
import json

from tempest_common.webpush import (
    WebPushDispatcher,
    WebPushError,
    WebPushGoneError,
    WebPushPayloadSchema,
    WebPushSubscriptionSchema,
)

dispatcher: WebPushDispatcher = WebPushDispatcher(
    "private_key.pem",
    vapid_subject="mailto:ops@example.com",
)


async def notify(subscription: WebPushSubscriptionSchema) -> str:
    payload = WebPushPayloadSchema(title="Order shipped", url="/orders/42")
    try:
        await dispatcher.send(subscription, payload)
    except WebPushGoneError:
        return "delete the subscription"
    except WebPushError:
        return "failed now; try later"
    return "handed to the push service"


from_the_browser: str = json.dumps(
    {
        "endpoint": "https://fcm.googleapis.com/fcm/send/abc",
        "expirationTime": None,
        "keys": {"p256dh": "BNc8...", "auth": "kQ9p..."},
    }
)
subscription: WebPushSubscriptionSchema = (
    WebPushSubscriptionSchema.model_validate_json(from_the_browser)
)
print(subscription.keys.auth)  # kQ9p...
print(WebPushPayloadSchema(title="Hi", url="/").to_json())  # {"title":"Hi","url":"/"}
```

`WebPushSubscriptionSchema` reads the JSON of `PushSubscription.toJSON()` as
the browser sends it. `WebPushPayloadSchema` has the fields the
`tempest-react-sdk` service worker reads; the click destination is the outer
`url`, not the one inside `data`. A `dict`, `str` or `bytes` is a payload
too.

!!! warning "`sub` is checked on construction"
    `vapid_subject` must be `mailto:<email>` or `https://<host>`; anything
    else is a `ValueError` right here (see
    [VAPID subject](security.md#vapid-subject)).

## Sending to many

`send_many` sends in parallel and returns the addresses that will never work
again, for you to delete. One failure does not stop the others:

```python
import asyncio

from tempest_common.webpush import (
    WebPushDispatcher,
    WebPushKeysSchema,
    WebPushSubscriptionSchema,
)

dispatcher: WebPushDispatcher = WebPushDispatcher(
    "private_key.pem", vapid_subject="mailto:ops@example.com"
)
keys: WebPushKeysSchema = WebPushKeysSchema(p256dh="BNc8...", auth="kQ9p...")
internal: WebPushSubscriptionSchema = WebPushSubscriptionSchema(
    endpoint="https://127.0.0.1/push", keys=keys
)

dead: list[str] = asyncio.run(
    dispatcher.send_many([internal], {"title": "Hi"}, max_concurrency=50)
)
print(dead)  # ['https://127.0.0.1/push']
```

The list holds:

- the subscription the push service declares dead: `404` or `410`, and the
  `400` of Microsoft's service, which is how it says so;
- the one whose keys cannot be used to encrypt;
- the one that points at a forbidden address, like the example's.

A passing failure (timeout, `5xx`, DNS error) goes to the log and stays out
of the list. Pass `max_concurrency` when sending to many people; without it,
every request starts at once.

## The address comes from the client

Whoever subscribes chooses the URL your server will call. The dispatcher only
accepts `https` to a public host, connects to the same IP it checked, follows
no redirect and has a time limit (`timeout`, 10 s). Run the same check when
you receive the subscription:

```python
import asyncio

from tempest_common.webpush import WebPushDispatcher, WebPushEndpointRefusedError

dispatcher: WebPushDispatcher = WebPushDispatcher(
    "private_key.pem", vapid_subject="mailto:ops@example.com"
)


async def main() -> None:
    try:
        await dispatcher.check_endpoint("https://10.0.0.8/admin")
    except WebPushEndpointRefusedError as error:
        print(error.permanent)  # True


asyncio.run(main())
```

With your own push service on the internal network, pass
`allow_private_networks=True`.

## The errors

| Class | When | What to do |
| --- | --- | --- |
| `WebPushGoneError` | the subscription will not come back | delete it |
| `WebPushEndpointRefusedError` | the address was refused before sending | delete it if `permanent` |
| `WebPushConfigurationError` | the VAPID claims cannot be signed | fix the configuration |
| `WebPushError` | any other failure; base of the three | try later |

They are `RuntimeError`, not HTTP errors: sending almost always runs outside
a request.

## Recap

- `WebPushDispatcher(key, vapid_subject=...)` in the `[webpush]` extra.
- `send` for one, `send_many` for many; delete what it returns.
- `check_endpoint` before storing the subscription.
