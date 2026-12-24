"""Event sourcing test support: the order events, an aggregate and a store.

The events and the ``Order`` aggregate are the ones of
``tempest-fastapi-sdk``'s ``tests/eventsourcing/support.py``. The SQL tables
and databases stay there; here :class:`MemoryEventStore` stands in for a
backend. It implements :class:`~tempest_common.eventsourcing.EventStore`
with the semantics the SDK's SQL store has (0-based versions, positions
``1, 2, 3, ...``, ``expected_version`` checked through the same private
helpers), and raises the conflict through
:func:`~tempest_common.eventsourcing.wrong_expected_version_error`, as a
backend written against this package would.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, ClassVar
from uuid import uuid4

from tempest_common.eventsourcing import (
    Aggregate,
    AppendResult,
    DomainEvent,
    EventMetadata,
    EventRegistry,
    RecordedEvent,
    Snapshot,
    StreamStateEnum,
    wrong_expected_version_error,
)
from tempest_common.eventsourcing.events import _check_expected_version


class OrderPlaced(DomainEvent):
    """An order was placed."""

    event_type: ClassVar[str] = "order.placed"

    order_id: str
    total_cents: int


class OrderShipped(DomainEvent):
    """An order was shipped."""

    event_type: ClassVar[str] = "order.shipped"

    order_id: str
    carrier: str = "post"


class OrderNoted(DomainEvent):
    """A note was attached; registered only by some tests."""

    event_type: ClassVar[str] = "order.noted"

    text: str


def make_registry() -> EventRegistry:
    """Return a registry with the two order events.

    Returns:
        EventRegistry: ``order.placed`` and ``order.shipped``.
    """
    return EventRegistry(OrderPlaced, OrderShipped)


class Order(Aggregate):
    """A tiny aggregate: placed once, shipped once."""

    def __init__(self, aggregate_id: str) -> None:
        """Create an empty order.

        Args:
            aggregate_id (str): The order id.
        """
        super().__init__(aggregate_id)
        self.total_cents: int = 0
        self.shipped: bool = False
        self.applied: int = 0

    def place(self, total_cents: int) -> None:
        """Place the order.

        Args:
            total_cents (int): The total.
        """
        self.record(OrderPlaced(order_id=self.aggregate_id, total_cents=total_cents))

    def ship(self) -> None:
        """Ship the order."""
        self.record(OrderShipped(order_id=self.aggregate_id))

    def apply(self, event: DomainEvent) -> None:
        """Fold one event.

        Args:
            event (DomainEvent): The event.
        """
        self.applied += 1
        if isinstance(event, OrderPlaced):
            self.total_cents += event.total_cents
        elif isinstance(event, OrderShipped):
            self.shipped = True

    def snapshot(self) -> dict[str, Any] | None:
        """Return the state.

        Returns:
            dict[str, Any] | None: The state.
        """
        return {"total_cents": self.total_cents, "shipped": self.shipped}

    def restore(self, state: dict[str, Any]) -> None:
        """Restore the state.

        Args:
            state (dict[str, Any]): The saved state.
        """
        self.total_cents = int(state["total_cents"])
        self.shipped = bool(state["shipped"])


class MemoryEventStore:
    """An in-process :class:`~tempest_common.eventsourcing.EventStore`."""

    def __init__(self, registry: EventRegistry) -> None:
        """Create an empty store.

        Args:
            registry (EventRegistry): Encodes and decodes the events.
        """
        self.registry: EventRegistry = registry
        self._log: list[RecordedEvent] = []
        self._streams: dict[str, list[RecordedEvent]] = {}
        self._snapshots: dict[str, Snapshot] = {}

    async def append(
        self,
        stream_id: str,
        events: Sequence[DomainEvent],
        /,
        *,
        expected_version: int | StreamStateEnum,
        metadata: EventMetadata | None = None,
    ) -> AppendResult:
        """Append all of ``events`` or none.

        Args:
            stream_id (str): The stream.
            events (Sequence[DomainEvent]): The events.
            expected_version (int | StreamStateEnum): The expectation.
            metadata (EventMetadata | None): Stored with every event.

        Returns:
            AppendResult: The new version and position.

        Raises:
            ValueError: When ``events`` is empty.
        """
        expected = _check_expected_version(expected_version)
        if not events:
            raise ValueError("append needs at least one event")
        encoded = [self.registry.encode(event) for event in events]
        stream = self._streams.get(stream_id)
        actual = len(stream) - 1 if stream else None
        refused = (
            (expected is StreamStateEnum.NO_STREAM and actual is not None)
            or (expected is StreamStateEnum.EXISTS and actual is None)
            or (isinstance(expected, int) and expected != actual)
        )
        if refused:
            raise wrong_expected_version_error(
                stream_id, expected_version=expected, actual_version=actual
            )
        target = self._streams.setdefault(stream_id, [])
        meta = metadata or EventMetadata()
        for (name, _), event in zip(encoded, events, strict=True):
            record = RecordedEvent(
                event_id=uuid4(),
                stream_id=stream_id,
                version=len(target),
                position=len(self._log) + 1,
                event_type=name,
                event=event,
                metadata=meta,
                recorded_at=datetime.now(UTC),
            )
            target.append(record)
            self._log.append(record)
        added = target[-len(events) :]
        return AppendResult(
            version=added[-1].version,
            position=added[-1].position,
            event_ids=tuple(record.event_id for record in added),
        )

    async def read_stream(
        self,
        stream_id: str,
        /,
        *,
        from_version: int | None = None,
        backwards: bool = False,
        limit: int | None = None,
    ) -> list[RecordedEvent]:
        """Read one stream.

        Args:
            stream_id (str): The stream.
            from_version (int | None): First version, inclusive.
            backwards (bool): Newest first.
            limit (int | None): Maximum events.

        Returns:
            list[RecordedEvent]: The events.
        """
        events = list(self._streams.get(stream_id, []))
        if backwards:
            events.reverse()
            if from_version is not None:
                events = [e for e in events if e.version <= from_version]
        elif from_version is not None:
            events = [e for e in events if e.version >= from_version]
        return events if limit is None else events[:limit]

    async def stream_version(self, stream_id: str, /) -> int | None:
        """Return the last version of a stream.

        Args:
            stream_id (str): The stream.

        Returns:
            int | None: The version, or ``None`` for a missing stream.
        """
        stream = self._streams.get(stream_id)
        return len(stream) - 1 if stream else None

    async def read_all(
        self,
        *,
        after_position: int | None = None,
        limit: int = 500,
    ) -> list[RecordedEvent]:
        """Read the log after a position.

        Args:
            after_position (int | None): Exclusive start.
            limit (int): Maximum events.

        Returns:
            list[RecordedEvent]: The events.
        """
        start = after_position or 0
        return [e for e in self._log if e.position > start][:limit]

    async def subscribe_all(
        self,
        *,
        after_position: int | None = None,
        poll_interval: float = 1.0,
    ) -> AsyncIterator[RecordedEvent]:
        """Yield the log after a position, polling for more.

        Args:
            after_position (int | None): Exclusive start.
            poll_interval (float): Seconds between polls.

        Yields:
            RecordedEvent: Each event, in position order.
        """
        position = after_position or 0
        while True:
            for event in await self.read_all(after_position=position):
                position = event.position
                yield event
            await asyncio.sleep(poll_interval)

    async def save_snapshot(
        self,
        stream_id: str,
        /,
        *,
        version: int,
        state: Mapping[str, Any],
    ) -> None:
        """Save a snapshot.

        Args:
            stream_id (str): The stream.
            version (int): The last folded version.
            state (Mapping[str, Any]): The state.
        """
        self._snapshots[stream_id] = Snapshot(stream_id, version, dict(state))

    async def load_snapshot(self, stream_id: str, /) -> Snapshot | None:
        """Return the latest snapshot.

        Args:
            stream_id (str): The stream.

        Returns:
            Snapshot | None: The snapshot, if any.
        """
        return self._snapshots.get(stream_id)


def make_store() -> MemoryEventStore:
    """Build a store over :func:`make_registry`.

    Returns:
        MemoryEventStore: The store.
    """
    return MemoryEventStore(make_registry())
