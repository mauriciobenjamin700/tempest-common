"""Event sourcing without a database driver: events, the store protocol, aggregates.

* :class:`DomainEvent` + :class:`EventRegistry` — typed Pydantic payloads,
  stored by type name.
* :class:`EventStore` — the protocol: append with optimistic concurrency,
  read a stream forwards or backwards, read and subscribe to the
  store-wide log (``$all``) by position, snapshots.
* :class:`Aggregate` + :class:`AggregateRepository` — load by replay (after a
  snapshot), save by one append, over any :class:`EventStore`.
* :class:`WrongExpectedVersionError` (409) and
  :func:`wrong_expected_version_error`, which builds it through
  :func:`tempest_common.errors.make_error`.

The backends (``SqlEventStore`` over SQLAlchemy, ``KurrentDBEventStore``),
their tables and the projection runner stay in ``tempest-fastapi-sdk``,
which implements this protocol.
"""

from tempest_common.eventsourcing.aggregate import Aggregate as Aggregate
from tempest_common.eventsourcing.aggregate import (
    AggregateRepository as AggregateRepository,
)
from tempest_common.eventsourcing.errors import (
    WrongExpectedVersionError as WrongExpectedVersionError,
)
from tempest_common.eventsourcing.errors import (
    wrong_expected_version_error as wrong_expected_version_error,
)
from tempest_common.eventsourcing.events import AppendResult as AppendResult
from tempest_common.eventsourcing.events import DomainEvent as DomainEvent
from tempest_common.eventsourcing.events import EventMetadata as EventMetadata
from tempest_common.eventsourcing.events import EventRegistry as EventRegistry
from tempest_common.eventsourcing.events import RecordedEvent as RecordedEvent
from tempest_common.eventsourcing.events import Snapshot as Snapshot
from tempest_common.eventsourcing.events import (
    StreamStateEnum as StreamStateEnum,
)
from tempest_common.eventsourcing.events import (
    UnknownEventTypeError as UnknownEventTypeError,
)
from tempest_common.eventsourcing.store import EventStore as EventStore

__all__: list[str] = [
    "Aggregate",
    "AggregateRepository",
    "AppendResult",
    "DomainEvent",
    "EventMetadata",
    "EventRegistry",
    "EventStore",
    "RecordedEvent",
    "Snapshot",
    "StreamStateEnum",
    "UnknownEventTypeError",
    "WrongExpectedVersionError",
    "wrong_expected_version_error",
]
