"""Event store errors, built through :func:`tempest_common.errors.make_error`.

:class:`WrongExpectedVersionError` is the optimistic-concurrency failure of
an :class:`~tempest_common.eventsourcing.EventStore`. A backend never raises
it directly: it raises what :func:`wrong_expected_version_error` returns, so
a web layer that registered its own subclass
(``register_error_class(WrongExpectedVersionError, ...)``) gets that class
instead, with the same ``code``, ``message`` and ``details``.
"""

from __future__ import annotations

from typing import Any

from tempest_common.errors import ConflictError, make_error
from tempest_common.eventsourcing.events import (
    StreamStateEnum,
    _expected_version_label,
)


class WrongExpectedVersionError(ConflictError):
    """Raised when an append's ``expected_version`` does not match the stream.

    Someone else appended to the stream between the read that produced
    ``expected_version`` and this append. The usual reaction is to reload
    the aggregate and decide again; retrying the same append blindly would
    discard the other writer's decision.

    The ``code`` and default ``message`` are the ones
    ``tempest-fastapi-sdk``'s ``WrongExpectedVersionException`` declares.
    The constructor is :class:`~tempest_common.errors.TempestError`'s, as
    :func:`~tempest_common.errors.make_error` requires; the three
    attributes below are read back from ``details``, which
    :func:`wrong_expected_version_error` fills.

    Attributes:
        stream_id (str): The stream the append targeted.
        expected_version (int | str): What the caller expected — a version
            number, or a :class:`~tempest_common.eventsourcing.StreamStateEnum`
            value (``"no_stream"``, ``"exists"``).
        actual_version (int | None): The stream's last version when the
            append was refused, or ``None`` when the stream does not exist.
    """

    message: str = "The stream was changed by another writer"
    code: str = "EVENTSOURCING_WRONG_EXPECTED_VERSION"

    def __init__(
        self,
        message: str | None = None,
        /,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the error and read its attributes from ``details``.

        Args:
            message (str | None): Human-readable explanation; ``None``
                keeps the class-level ``message``.
            code (str | None): Override the class-level ``code``.
            details (dict[str, Any] | None): ``stream_id``,
                ``expected_version`` and ``actual_version``; a missing key
                reads as ``""``, ``""`` and ``None``.
        """
        super().__init__(message, code=code, details=details)
        stream_id: object = self.details.get("stream_id", "")
        expected: object = self.details.get("expected_version", "")
        actual: object = self.details.get("actual_version")
        self.stream_id: str = str(stream_id)
        self.expected_version: int | str = (
            expected if isinstance(expected, int | str) else str(expected)
        )
        self.actual_version: int | None = (
            actual if isinstance(actual, int) and not isinstance(actual, bool) else None
        )


def wrong_expected_version_error(
    stream_id: str,
    *,
    expected_version: int | StreamStateEnum,
    actual_version: int | None,
) -> WrongExpectedVersionError:
    """Build the error an event store raises on a concurrency conflict.

    The message and ``details`` are the ones ``tempest-fastapi-sdk``'s
    ``WrongExpectedVersionException`` builds, and the error goes through
    :func:`~tempest_common.errors.make_error`, so a registered subclass
    comes back instead of :class:`WrongExpectedVersionError`. The caller
    raises it: ``raise wrong_expected_version_error(...) from exc``.

    Args:
        stream_id (str): The stream the append targeted.
        expected_version (int | StreamStateEnum): The append's expectation;
            an enum member is stored as its plain value.
        actual_version (int | None): The stream's last version, or ``None``
            when the stream does not exist.

    Returns:
        WrongExpectedVersionError: The error, or its registered subclass.
    """
    label = _expected_version_label(expected_version)
    return make_error(
        WrongExpectedVersionError,
        f"Stream {stream_id!r} expected version {label!r}, actual {actual_version!r}",
        details={
            "stream_id": stream_id,
            "expected_version": label,
            "actual_version": actual_version,
        },
    )


__all__: list[str] = [
    "WrongExpectedVersionError",
    "wrong_expected_version_error",
]
