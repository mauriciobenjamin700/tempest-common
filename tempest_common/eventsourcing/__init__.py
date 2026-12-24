"""Event sourcing: events, the store protocol, aggregates, a KurrentDB store.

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
* :class:`KurrentDBEventStore` — the protocol on KurrentDB (``[kurrentdb]``
  extra, imported on first use).

``SqlEventStore`` over SQLAlchemy, its tables and the projection runner stay
in ``tempest-fastapi-sdk``, which implements this protocol.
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
from tempest_common.eventsourcing.kurrentdb import (
    SNAPSHOT_EVENT_TYPE as SNAPSHOT_EVENT_TYPE,
)
from tempest_common.eventsourcing.kurrentdb import (
    KurrentDBEventStore as KurrentDBEventStore,
)
from tempest_common.eventsourcing.store import EventStore as EventStore

__all__: list[str] = [
    "SNAPSHOT_EVENT_TYPE",
    "Aggregate",
    "AggregateRepository",
    "AppendResult",
    "DomainEvent",
    "EventMetadata",
    "EventRegistry",
    "EventStore",
    "KurrentDBEventStore",
    "RecordedEvent",
    "Snapshot",
    "StreamStateEnum",
    "UnknownEventTypeError",
    "WrongExpectedVersionError",
    "wrong_expected_version_error",
]
