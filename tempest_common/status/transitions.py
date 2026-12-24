"""The table of allowed status changes, and the check against it."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import Enum
from typing import Any, Generic, TypeVar

from tempest_common.errors import (
    ConflictError,
    ErrorFactory,
    TempestError,
    make_error,
)

StatusT = TypeVar("StatusT", bound=Enum)


class InvalidStatusTransitionError(ConflictError):
    """Raised when a status change is not in the table (HTTP ``409``).

    The default of :class:`StatusTransitions`; pass ``exception=`` to raise one
    of your domain. ``details`` carries ``current``, ``target`` and
    ``allowed``.
    """

    message: str = "This status change is not allowed"
    code: str = "INVALID_STATUS_TRANSITION"


class StatusTransitions(Generic[StatusT]):
    """The status changes an entity may go through.

    Only the table and the check: no workflow engine and no side effect. Build
    it once, at module level, from an enum::

        ORDER_FLOW: StatusTransitions[OrderStatusEnum] = StatusTransitions(
            {
                OrderStatusEnum.PENDING: {
                    OrderStatusEnum.PAID,
                    OrderStatusEnum.CANCELED,
                },
                OrderStatusEnum.PAID: {OrderStatusEnum.SHIPPED},
            },
            exception=OrderStatusError,
        )

    Every method takes the enum member or its value, so a status read from the
    database as text needs no conversion. A value the enum does not have is a
    ``ValueError``, not a refused change: the table cannot say anything about
    it.
    """

    def __init__(
        self,
        table: Mapping[StatusT, Iterable[StatusT]],
        *,
        exception: type[TempestError] | ErrorFactory = InvalidStatusTransitionError,
    ) -> None:
        """Check and copy the table.

        Args:
            table (Mapping[StatusT, Iterable[StatusT]]): Each status and the
                ones it may change to. A status left out has no way out.
                Repeating a status is refused unless it is listed under
                itself.
            exception (type[TempestError] | ErrorFactory): What
                :meth:`ensure` raises. A ``TempestError`` subclass goes through
                :func:`~tempest_common.errors.make_error`, so a class a web
                layer registered for it comes back. Anything else is called as
                ``exception(message, code=None, details=...)``, which is the
                constructor of ``tempest-fastapi-sdk``'s ``AppException``.

        Raises:
            ValueError: When the table is empty.
            TypeError: When a status is not an enum member, or two enums are
                mixed.
        """
        if not table:
            raise ValueError("StatusTransitions needs at least one status")
        first: object = next(iter(table))
        if not isinstance(first, Enum):
            raise TypeError(f"{first!r} is not an enum member")
        self._enum: type[StatusT] = type(next(iter(table)))
        self._table: dict[StatusT, frozenset[StatusT]] = {}
        for origin, targets in table.items():
            reachable = frozenset(targets)
            for status in (origin, *reachable):
                if not isinstance(status, self._enum):
                    raise TypeError(f"{status!r} is not a {self._enum.__name__} member")
            self._table[origin] = reachable
        self._exception: type[TempestError] | ErrorFactory = exception

    def _member(self, status: StatusT | str | int) -> StatusT:
        """Turn a stored value into the enum member.

        Args:
            status (StatusT | str | int): The member or its value.

        Returns:
            StatusT: The member.

        Raises:
            ValueError: When the enum has no such value.
        """
        return self._enum(status)

    def allows(
        self,
        current: StatusT | str | int,
        target: StatusT | str | int,
    ) -> bool:
        """Tell whether a change is in the table.

        Args:
            current (StatusT | str | int): The status now.
            target (StatusT | str | int): The status wanted.

        Returns:
            bool: ``True`` when the change is allowed.

        Raises:
            ValueError: When the enum has no such value.
        """
        reachable = self._table.get(self._member(current), frozenset())
        return self._member(target) in reachable

    def allowed_from(self, current: StatusT | str | int) -> list[StatusT]:
        """List the next statuses, for an API to offer only valid actions.

        Args:
            current (StatusT | str | int): The status now.

        Returns:
            list[StatusT]: The members in the order the enum declares them,
            ``[]`` for a status with no way out.

        Raises:
            ValueError: When the enum has no such value.
        """
        reachable = self._table.get(self._member(current), frozenset())
        return [status for status in self._enum if status in reachable]

    def is_terminal(self, status: StatusT | str | int) -> bool:
        """Tell whether a status can no longer change into another.

        Args:
            status (StatusT | str | int): The status.

        Returns:
            bool: ``True`` when it has no way out. One listed only under
            itself is terminal too.

        Raises:
            ValueError: When the enum has no such value.
        """
        member = self._member(status)
        return not self._table.get(member, frozenset()) - {member}

    def ensure(
        self,
        current: StatusT | str | int,
        target: StatusT | str | int,
    ) -> StatusT:
        """Return the new status, or raise when the change is not allowed.

        Args:
            current (StatusT | str | int): The status now.
            target (StatusT | str | int): The status wanted.

        Returns:
            StatusT: The member of ``target``, ready to be stored.

        Raises:
            InvalidStatusTransitionError: When the change is not in the table;
                it is the class given as ``exception`` when there is one.
            ValueError: When the enum has no such value.
        """
        if self.allows(current, target):
            return self._member(target)
        raise self._refusal(self._member(current), self._member(target))

    def _refusal(self, current: StatusT, target: StatusT) -> BaseException:
        """Build the exception of a refused change.

        Args:
            current (StatusT): The status now.
            target (StatusT): The status wanted.

        Returns:
            BaseException: The exception to raise.
        """
        details: dict[str, Any] = {
            "current": current.value,
            "target": target.value,
            "allowed": [status.value for status in self.allowed_from(current)],
        }
        exception = self._exception
        if isinstance(exception, type) and issubclass(exception, TempestError):
            return make_error(exception, details=details)
        declared: object = getattr(exception, "message", None)
        message = (
            declared
            if isinstance(declared, str)
            else InvalidStatusTransitionError.message
        )
        return exception(message, code=None, details=details)


__all__: list[str] = [
    "InvalidStatusTransitionError",
    "StatusTransitions",
]
