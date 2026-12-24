---
description: "Use to tell somebody about a critical failure, once per defect; covers deduplication, a ceiling per source, the e-mail channel and your own channel."
---

# Alerts

A critical failure in the log wakes nobody up, and one e-mail per error floods
the inbox in the middle of an incident. `AlertNotifier` sits between the two: it
delivers **one alert per defect per window** and counts the ones it held back.

No extra needed.

## Complete example

```python
import asyncio
from collections.abc import Sequence

from tempest_common.alerts import (
    AlertNotifier,
    AlertSchema,
    AlertSourceEnum,
    EmailAlertChannel,
)
from tempest_common.redaction import RedactionPolicy


class PrintMailer:
    """Swap in your e-mail client: it only needs this method."""

    async def send(self, to: list[str], subject: str, body: str, /) -> None:
        """Show what would be sent."""
        print(to, subject)


async def oncall() -> Sequence[str]:
    """Say who receives; called once per delivery."""
    return ["ops@example.com"]


def job_failed(name: str, error: Exception) -> AlertSchema:
    """Build the alert, already free of secrets and personal data."""
    return AlertSchema(
        source=AlertSourceEnum.TASK_FAILURE,
        fingerprint=f"{name}:{type(error).__name__}",
        title=f"Job {name}: {type(error).__name__}",
        summary=RedactionPolicy().redact_text(str(error)),
        details={"job": name},
    )


async def main() -> None:
    notifier: AlertNotifier = AlertNotifier(
        EmailAlertChannel(PrintMailer()), oncall, environment="production"
    )
    alert: AlertSchema = job_failed("billing", TimeoutError("token=s3cr3t"))
    print(alert.summary)  # token=[REDACTED]
    print([await notifier.notify(alert) for _ in range(3)])


asyncio.run(main())
```

One e-mail goes out, and the list says which call delivered it:

```text
token=[REDACTED]
['ops@example.com'] [ALERT] [production] Job billing: TimeoutError
[True, False, False]
```

The body is plain text: title, summary, source, environment, date, each item of
`details` and, when there is one, the `traceback`. An error message holding HTML
does not become markup in the admin's inbox.

!!! warning "`AlertSchema` redacts nothing"
    Whoever builds the alert decides what goes in. Pass the message through
    [`RedactionPolicy.redact_text`](redaction.md) first, as in the example.

## What "the same defect" is

It is the `fingerprint`. Pick parts that repeat for the same defect (the job
name and the exception type) and leave out what changes every time (an id, a
timestamp).

| Limit | Default | What it does |
| --- | --- | --- |
| `window_seconds` | `900` | After a delivery, the same `fingerprint` stays quiet for this long. |
| `max_per_window` | `20` | Delivery ceiling per window, across the fingerprints of **one** source. |

The next delivery of the same `fingerprint` reports in `suppressed` how many
were held back. The ceiling is per source (`AlertSourceEnum`): a flood of app
reports does not spend the quota of the API errors.

## Several processes: count in Redis

By default each process counts on its own, and two workers deliver the same
defect twice. Pass `backend=` with a `redis.asyncio.Redis` (or another
[`ThrottleBackend`](throttle.md)) to share the counters. When the backend fails,
the notifier logs a `WARNING` and counts in memory: the alert still goes out.

## Your own channel

Use your own channel for push or chat. It is a class with one `send` method:

```python
import asyncio
from collections.abc import Sequence

from tempest_common.alerts import AlertNotifier, AlertSchema, AlertSourceEnum


class ChatChannel:
    """Delivers the alert to a chat; here, it only keeps the text."""

    def __init__(self) -> None:
        """Start with no message."""
        self.messages: list[str] = []

    async def send(self, alert: AlertSchema, recipients: Sequence[str], /) -> None:
        """One message per recipient."""
        self.messages += [f"{room}: {alert.title}" for room in recipients]


async def rooms() -> Sequence[str]:
    """The rooms that receive."""
    return ["#oncall"]


async def main() -> None:
    channel: ChatChannel = ChatChannel()
    notifier: AlertNotifier = AlertNotifier(channel, rooms)
    notifier.dispatch(
        AlertSchema(
            source=AlertSourceEnum.CONSUMER_FAILURE,
            fingerprint="orders",
            title="Consumer orders stopped",
            summary="no connection",
        )
    )
    await notifier.drain()
    print(channel.messages)  # ['#oncall: Consumer orders stopped']


asyncio.run(main())
```

`dispatch` schedules the delivery and returns at once, for a path that must
answer before the message goes out. `drain` waits for the scheduled ones: call
it on shutdown.

## The alert never becomes a second error

`notify` does not raise. A channel that fails, an empty recipient list or a
lookup that breaks becomes a record on the `tempest_common.alerts` logger, and
the call returns `False`.

!!! info "In `tempest-fastapi-sdk`"
    The SDK adds what builds the alert (the API's `5xx`, the app's crash) and
    the recipients read from the `.env` or from the user table.

## Recap

- `AlertNotifier(channel, recipients)` delivers one alert per `fingerprint` per
  window, with a ceiling per source, and never raises.
- `EmailAlertChannel` sends plain text through any object with
  `send(to, subject, body)`.
- `backend=` with Redis shares the counters between processes.
- Redact the message before you build the `AlertSchema`.
