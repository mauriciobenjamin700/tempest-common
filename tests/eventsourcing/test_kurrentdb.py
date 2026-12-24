"""``KurrentDBEventStore`` without a node: extra, metadata, error bridge.

What the server does with the calls is in ``test_kurrentdb_live.py``
(``make test-docker``). The client here is a stub, so these tests only pin
what this package decides.
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any

import pytest

from tempest_common.errors import register_error_class
from tempest_common.eventsourcing import (
    EventMetadata,
    EventStore,
    KurrentDBEventStore,
    StreamStateEnum,
    WrongExpectedVersionError,
)
from tempest_common.eventsourcing.kurrentdb import _decode_metadata, _encode_metadata
from tests.eventsourcing.support import OrderPlaced, make_registry


class _ConflictingClient:
    """Refuses every append the way the client does on a stale version."""

    def __init__(self, actual_version: object) -> None:
        self.actual_version = actual_version

    async def append_to_stream(self, *_: Any, **__: Any) -> int:
        from kurrentdbclient.exceptions import WrongCurrentVersionError

        raise WrongCurrentVersionError(
            "stream position mismatch",
            actual_version=self.actual_version,  # type: ignore[arg-type]
        )


class _UnusedClient:
    """A client closed before its first call, or closed twice."""

    async def close(self) -> None:
        from kurrentdbclient.exceptions import ProgrammingError

        raise ProgrammingError("Connection was never established")


def build(client: object) -> KurrentDBEventStore:
    """Build a store over a stub client."""
    return KurrentDBEventStore(client, registry=make_registry())  # type: ignore[arg-type]


class TestConflict:
    async def test_the_client_error_becomes_wrong_expected_version(self) -> None:
        store = build(_ConflictingClient(4))
        with pytest.raises(WrongExpectedVersionError) as caught:
            await store.append(
                "order-42",
                [OrderPlaced(order_id="42", total_cents=1)],
                expected_version=3,
            )
        assert caught.value.status_code == 409
        assert caught.value.details == {
            "stream_id": "order-42",
            "expected_version": 3,
            "actual_version": 4,
        }
        assert type(caught.value.__cause__).__name__ == "WrongCurrentVersionError"

    async def test_a_missing_stream_has_no_actual_version(self) -> None:
        store = build(_ConflictingClient(object()))
        with pytest.raises(WrongExpectedVersionError) as caught:
            await store.append(
                "order-42",
                [OrderPlaced(order_id="42", total_cents=1)],
                expected_version=StreamStateEnum.EXISTS,
            )
        assert caught.value.actual_version is None
        assert caught.value.expected_version == "exists"

    async def test_a_registered_class_is_raised_instead(self) -> None:
        class RegisteredConflictError(WrongExpectedVersionError):
            """Stand-in for the SDK's exception."""

        register_error_class(WrongExpectedVersionError, RegisteredConflictError)
        store = build(_ConflictingClient(4))
        with pytest.raises(RegisteredConflictError):
            await store.append(
                "order-42",
                [OrderPlaced(order_id="42", total_cents=1)],
                expected_version=3,
            )


class TestStore:
    async def test_it_is_an_event_store(self) -> None:
        assert isinstance(build(_UnusedClient()), EventStore)

    async def test_closing_an_idle_store_is_a_no_op(self) -> None:
        await build(_UnusedClient()).close()

    async def test_an_append_without_events_is_refused(self) -> None:
        with pytest.raises(ValueError, match="at least one event"):
            await build(_UnusedClient()).append("s", [], expected_version=0)

    def test_the_type_filter_is_one_escaped_group(self) -> None:
        """One group: the client anchors only the ends of the joined patterns."""
        assert build(_UnusedClient())._type_filter() == (
            r"(?:order\.placed|order\.shipped)",
        )


class TestMetadata:
    def test_round_trip_uses_kurrentdb_keys(self) -> None:
        metadata = EventMetadata(
            correlation_id="c", causation_id="m", extra={"user": 1}
        )
        raw = _encode_metadata(metadata)
        assert b'"$correlationId": "c"' in raw
        assert b'"$causationId": "m"' in raw
        assert _decode_metadata(raw) == metadata

    @pytest.mark.parametrize("raw", [b"", b"[]", b'"x"'])
    def test_absent_or_foreign_metadata_reads_as_empty(self, raw: bytes) -> None:
        assert _decode_metadata(raw) == EventMetadata()


def test_the_package_imports_without_the_extra() -> None:
    """``eventsourcing`` imports without the client; ``from_uri`` names the extra."""
    code = (
        "import sys; sys.modules['kurrentdbclient'] = None\n"
        "import tempest_common.eventsourcing as es\n"
        "try:\n"
        "    es.KurrentDBEventStore.from_uri(\n"
        "        'kurrentdb://x', registry=es.EventRegistry()\n"
        "    )\n"
        "except ImportError as error:\n"
        "    print(error)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert "tempest-common[kurrentdb]" in result.stdout
