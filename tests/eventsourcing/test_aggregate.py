"""``Aggregate`` + ``AggregateRepository`` over an in-memory store.

Ported from ``tempest-fastapi-sdk``'s ``tests/eventsourcing/test_aggregate.py``,
which runs the same cases over its SQL store.
"""

from __future__ import annotations

import pytest

from tempest_common.eventsourcing import (
    Aggregate,
    AggregateRepository,
    DomainEvent,
    EventMetadata,
    EventStore,
    WrongExpectedVersionError,
)
from tests.eventsourcing.support import Order, make_store


def test_the_memory_store_satisfies_the_protocol() -> None:
    """The test double is an ``EventStore``, so the cases below mean something."""
    assert isinstance(make_store(), EventStore)


async def test_save_then_load_replays() -> None:
    """A saved aggregate loads back with the same state and version."""
    store = make_store()
    orders = AggregateRepository(store, Order, stream_prefix="order-")
    assert await orders.load("1") is None

    order = Order("1")
    order.place(500)
    order.ship()
    result = await orders.save(order, metadata=EventMetadata(correlation_id="c"))
    assert result is not None
    assert (result.version, order.version, order.pending_events) == (1, 1, ())
    assert await orders.save(order) is None

    loaded = await orders.load("1")
    assert loaded is not None
    assert (loaded.total_cents, loaded.shipped, loaded.version) == (500, True, 1)
    events = await store.read_stream("order-1")
    assert [e.metadata.correlation_id for e in events] == ["c", "c"]


async def test_stale_aggregate_is_refused_and_keeps_its_events() -> None:
    """Two copies loaded at the same version: the second save conflicts."""
    orders = AggregateRepository(make_store(), Order)
    first = Order("1")
    first.place(1)
    await orders.save(first)

    a = await orders.load("1")
    b = await orders.load("1")
    assert a is not None and b is not None
    a.place(2)
    b.place(3)
    await orders.save(a)
    with pytest.raises(WrongExpectedVersionError) as caught:
        await orders.save(b)
    assert len(b.pending_events) == 1
    assert (caught.value.expected_version, caught.value.actual_version) == (0, 1)


async def test_creating_an_existing_aggregate_conflicts() -> None:
    """A fresh aggregate saves with ``NO_STREAM``; a duplicate id is refused."""
    orders = AggregateRepository(make_store(), Order)
    first = Order("dup")
    first.place(1)
    await orders.save(first)
    duplicate = Order("dup")
    duplicate.place(1)
    with pytest.raises(WrongExpectedVersionError) as caught:
        await orders.save(duplicate)
    assert caught.value.expected_version == "no_stream"


async def test_snapshots_skip_the_replayed_prefix() -> None:
    """With ``snapshot_every=3`` the load applies only events after it."""
    store = make_store()
    orders = AggregateRepository(store, Order, snapshot_every=3)
    order = Order("s")
    for _ in range(4):
        order.place(10)
        await orders.save(order)
    snapshot = await store.load_snapshot("s")
    assert snapshot is not None
    assert (snapshot.version, snapshot.state) == (
        2,
        {"total_cents": 30, "shipped": False},
    )

    loaded = await orders.load("s")
    assert loaded is not None
    assert (loaded.total_cents, loaded.version, loaded.applied) == (40, 3, 1)


async def test_snapshot_marks_crossed_by_one_append() -> None:
    """One append crossing a multiple saves the snapshot at its last version."""
    store = make_store()
    orders = AggregateRepository(store, Order, snapshot_every=2)
    order = Order("b")
    for _ in range(5):
        order.place(1)
    await orders.save(order)
    snapshot = await store.load_snapshot("b")
    assert snapshot is not None
    assert snapshot.version == 4


async def test_no_snapshot_when_the_aggregate_opts_out() -> None:
    """``snapshot()`` returning ``None`` writes nothing at the mark."""

    class Plain(Order):
        def snapshot(self) -> None:
            return None

    store = make_store()
    orders = AggregateRepository(store, Plain, snapshot_every=1)
    order = Plain("p")
    order.place(1)
    await orders.save(order)
    assert await store.load_snapshot("p") is None


def test_invalid_snapshot_every() -> None:
    """``snapshot_every`` must be positive."""
    with pytest.raises(ValueError):
        AggregateRepository(object(), Order, snapshot_every=0)  # type: ignore[arg-type]


def test_stream_id_uses_the_prefix() -> None:
    """The stream of an aggregate is ``prefix + id``."""
    assert AggregateRepository(make_store(), Order, stream_prefix="order-").stream_id(
        "42"
    ) == ("order-42")


def test_base_aggregate_requires_apply_and_restore() -> None:
    """The base class names what a subclass must implement."""

    class Bare(Aggregate):
        pass

    bare = Bare("x")
    assert bare.snapshot() is None
    with pytest.raises(NotImplementedError, match="apply"):
        bare.record(DomainEvent())
    with pytest.raises(NotImplementedError, match="restore"):
        bare.restore({})
