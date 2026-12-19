"""``WrongExpectedVersionError`` and the ``make_error`` path it is raised through.

Without a registration the store raises the framework-free class. With a
web-layer subclass registered -- here the ``AppException`` stand-in of
``tests/errors/test_http_bridge.py``, which copies the FastAPI/Starlette
constructors -- the same store code raises that subclass, with the
``code``, ``details`` and ``message`` ``tempest-fastapi-sdk``'s
``WrongExpectedVersionException`` produces today.

The SDK's class takes ``(stream_id, *, expected_version, actual_version)``,
which ``make_error`` cannot call: it builds ``cls(message, code=...,
details=...)``. :class:`FakeWrongExpectedVersionException` shows a
constructor that accepts both shapes, the one the SDK needs before it
registers.
"""

from __future__ import annotations

from typing import Any

import pytest

from tempest_common.errors import (
    ConflictError,
    ErrorKindEnum,
    TempestError,
    make_error,
    register_error_class,
)
from tempest_common.eventsourcing import (
    StreamStateEnum,
    WrongExpectedVersionError,
    wrong_expected_version_error,
)
from tests.errors.test_http_bridge import FakeAppException, FakeHTTPException
from tests.eventsourcing.support import OrderPlaced, make_store

CODE: str = "EVENTSOURCING_WRONG_EXPECTED_VERSION"


class FakeConflictException(FakeAppException):
    """``ConflictException``: the SDK's generic ``409``."""

    status_code: int = 409
    message: str = "Resource conflict"
    code: str = "CONFLICT"


_UNSET: Any = object()


class FakeWrongExpectedVersionException(  # noqa: N818
    FakeConflictException, WrongExpectedVersionError
):
    """The SDK class, with a constructor ``make_error`` can call."""

    message: str = "The stream was changed by another writer"
    code: str = CODE

    def __init__(
        self,
        stream_id: str,
        *,
        expected_version: int | str = _UNSET,
        actual_version: int | None = _UNSET,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Build from the SDK's keywords, or from ``make_error``'s shape.

        Args:
            stream_id (str): The stream, or the message when called by
                ``make_error`` (no ``expected_version``).
            expected_version (int | str): The expectation.
            actual_version (int | None): The stream's last version.
            code (str | None): Override the class code.
            details (dict[str, Any] | None): ``make_error``'s details.
        """
        if expected_version is _UNSET:
            context = dict(details or {})
            message = stream_id
            stream_id = str(context.get("stream_id", ""))
            expected_version = context.get("expected_version", "")
            actual_version = context.get("actual_version")
        else:
            message = (
                f"Stream {stream_id!r} expected version {expected_version!r}, "
                f"actual {actual_version!r}"
            )
            context = {
                "stream_id": stream_id,
                "expected_version": expected_version,
                "actual_version": actual_version,
            }
        self.stream_id = stream_id
        self.expected_version = expected_version
        self.actual_version = actual_version
        super().__init__(message, code=code, details=context)


class TestTheFrameworkFreeClass:
    """What a Django project, or anyone without a registration, gets."""

    def test_category_code_and_message(self) -> None:
        """A ``409`` conflict with the SDK's ``code`` and default message."""
        assert issubclass(WrongExpectedVersionError, ConflictError)
        assert WrongExpectedVersionError.kind is ErrorKindEnum.CONFLICT
        assert WrongExpectedVersionError.status_code == 409
        assert WrongExpectedVersionError.code == CODE
        assert (
            WrongExpectedVersionError.message
            == "The stream was changed by another writer"
        )

    def test_make_error_returns_it_without_a_registration(self) -> None:
        """Nothing registered: the builder returns this package's class."""
        error = wrong_expected_version_error(
            "order-42", expected_version=3, actual_version=4
        )
        assert type(error) is WrongExpectedVersionError
        assert type(make_error(WrongExpectedVersionError)) is (
            WrongExpectedVersionError
        )

    def test_the_builder_matches_the_sdk_message_and_details(self) -> None:
        """Message and details are the ones the SDK exception builds."""
        error = wrong_expected_version_error(
            "order-42", expected_version=StreamStateEnum.NO_STREAM, actual_version=0
        )
        assert error.message == (
            "Stream 'order-42' expected version 'no_stream', actual 0"
        )
        assert str(error) == error.message
        assert error.code == CODE
        assert error.details == {
            "stream_id": "order-42",
            "expected_version": "no_stream",
            "actual_version": 0,
        }
        assert (error.stream_id, error.expected_version, error.actual_version) == (
            "order-42",
            "no_stream",
            0,
        )

    def test_attributes_default_without_details(self) -> None:
        """Built bare, the attributes fall back instead of failing."""
        error = WrongExpectedVersionError()
        assert (error.stream_id, error.expected_version, error.actual_version) == (
            "",
            "",
            None,
        )
        flagged = WrongExpectedVersionError(details={"actual_version": True})
        assert flagged.actual_version is None

    async def test_the_store_raises_it(self) -> None:
        """A store written against this package raises the plain class."""
        store = make_store()
        with pytest.raises(WrongExpectedVersionError) as caught:
            await store.append(
                "s", [OrderPlaced(order_id="1", total_cents=1)], expected_version=0
            )
        assert type(caught.value) is WrongExpectedVersionError
        assert caught.value.actual_version is None


@pytest.fixture
def registered() -> None:
    """Register the SDK stand-in, as the SDK 1.3.4 would at import."""
    register_error_class(WrongExpectedVersionError, FakeWrongExpectedVersionException)


@pytest.mark.usefixtures("registered")
class TestTheRegisteredClass:
    """The same store code raises the web layer's exception."""

    async def test_the_store_raises_the_replacement(self) -> None:
        """``code``, ``details`` and ``message`` survive the replacement."""
        store = make_store()
        placed = OrderPlaced(order_id="1", total_cents=1)
        await store.append("s", [placed], expected_version=StreamStateEnum.NO_STREAM)
        with pytest.raises(WrongExpectedVersionError) as caught:
            await store.append("s", [placed], expected_version=5)
        error = caught.value
        assert type(error) is FakeWrongExpectedVersionException
        assert isinstance(error, FakeHTTPException)
        assert isinstance(error, TempestError)
        assert error.status_code == 409
        assert error.code == CODE
        assert error.message == "Stream 's' expected version 5, actual 0"
        assert error.detail == error.message
        assert error.details == {
            "stream_id": "s",
            "expected_version": 5,
            "actual_version": 0,
        }
        assert (error.stream_id, error.expected_version, error.actual_version) == (
            "s",
            5,
            0,
        )

    def test_the_sdk_constructor_still_builds_the_same_error(self) -> None:
        """Raised the SDK's old way, the replacement carries the same values."""
        direct = FakeWrongExpectedVersionException(
            "s", expected_version=5, actual_version=0
        )
        built = wrong_expected_version_error("s", expected_version=5, actual_version=0)
        assert (direct.message, direct.code, direct.details) == (
            built.message,
            built.code,
            built.details,
        )
