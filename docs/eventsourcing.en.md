---
description: "Event sourcing without a database: DomainEvent, EventRegistry, the EventStore protocol, Aggregate and AggregateRepository, and WrongExpectedVersionError (409)."
---

# Event sourcing

In event sourcing an aggregate's state is not a row that gets updated: it
is the sum of the events that happened to it. Saving is appending events
to a *stream*; loading is replaying them.

`tempest_common.eventsourcing` holds the part that needs no database:

- `DomainEvent`: the typed (Pydantic) payload of each event, immutable;
- `EventRegistry`: keeps each class by type name, to encode and decode;
- `EventStore`: the protocol every backend implements (append with
  optimistic concurrency, stream reads, the store-wide `$all` log,
  snapshots);
- `Aggregate` + `AggregateRepository`: load by replaying the stream, save
  with a single append;
- `WrongExpectedVersionError` (`409`) and `wrong_expected_version_error`,
  the concurrency conflict.

The backends (`SqlEventStore` over SQLAlchemy, `KurrentDBEventStore`), their
tables and the `ProjectionRunner` stay in `tempest-fastapi-sdk`, which
implements this protocol and re-exports the same objects from here.

## Complete example: event, aggregate and registry

```python
from typing import ClassVar

from tempest_common.eventsourcing import Aggregate, DomainEvent, EventRegistry


class OrderPlaced(DomainEvent):
    event_type: ClassVar[str] = "order.placed"

    order_id: str
    total_cents: int


class Order(Aggregate):
    def __init__(self, aggregate_id: str) -> None:
        super().__init__(aggregate_id)
        self.total_cents: int = 0

    def place(self, total_cents: int) -> None:
        self.record(OrderPlaced(order_id=self.aggregate_id, total_cents=total_cents))

    def apply(self, event: DomainEvent) -> None:
        if isinstance(event, OrderPlaced):
            self.total_cents += event.total_cents


registry = EventRegistry(OrderPlaced)
order = Order("42")
order.place(990)
print(order.total_cents)  # 990
print(len(order.pending_events))  # 1

name, data = registry.encode(order.pending_events[0])
print(name, data)  # order.placed {'order_id': '42', 'total_cents': 990}
print(registry.decode(name, data) == order.pending_events[0])  # True
```

What happened:

1. `OrderPlaced` declares `event_type`: that is the stored name. Declare it
   before the first event is stored, so renaming the class orphans nothing.
2. `place` is a command: it decides the event and calls `record`, which
   applies it (`apply`) and queues it in `pending_events`.
3. The registry encodes the event as `(name, JSON object)` and decodes it
   back into the same class. An unregistered type raises
   `UnknownEventTypeError` (a `LookupError`) both ways.

With an `EventStore`, `AggregateRepository(store, Order,
stream_prefix="order-")` does `load("42")` (replays the `order-42` stream,
after the latest snapshot when `snapshot_every` is set) and `save(order)`
(one append with the loaded version as `expected_version`).

## Complete example: the concurrency conflict

Two processes loaded the aggregate at version `3`; the first one saved. The
second one's append expects `3` and finds `4`. The backend raises what
`wrong_expected_version_error` returns:

```python
from tempest_common.eventsourcing import (
    WrongExpectedVersionError,
    wrong_expected_version_error,
)

try:
    raise wrong_expected_version_error(
        "order-42", expected_version=3, actual_version=4
    )
except WrongExpectedVersionError as exc:
    print(exc.status_code, exc.code)  # 409 EVENTSOURCING_WRONG_EXPECTED_VERSION
    print(exc.message)  # Stream 'order-42' expected version 3, actual 4
    print(exc.actual_version)  # 4
```

The right reaction is to reload the aggregate and decide again. Retrying
the same append blindly discards the other process's decision.

!!! tip "Why a builder, and not `raise WrongExpectedVersionError(...)`"
    `wrong_expected_version_error` goes through [`make_error`](errors.md).
    A web layer that registered its own subclass
    (`register_error_class(WrongExpectedVersionError, ...)`) gets that
    subclass, with the same `code`, `message` and `details`, and
    `except WrongExpectedVersionError` keeps catching it.

## Recap

- An event is an immutable fact; the state is the sum of the events.
- `EventRegistry` ties the stored name to the class.
- `Aggregate.record` applies and queues; `AggregateRepository` loads and
  saves over any `EventStore`.
- A conflict is `WrongExpectedVersionError` (`409`), built by
  `wrong_expected_version_error`.
