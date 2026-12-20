"""Framework-free async resource lifecycle contract.

Separates opening, closing, connected-state inspection and async context
management from any web framework's dependency injection layer. Subclasses
such as :class:`~tempest_common.cache.AsyncRedisManager` inherit
:class:`AsyncResourceLifecycle` so callers outside FastAPI (Django,
workers, CLIs, scripts) can manage them with ``async with manager:`` or
``async with manager.lifespan():``.

``tempest-fastapi-sdk``'s ``LifespanDependencyMixin`` adds only the
FastAPI ``Depends(..., scope="lifespan")`` adapter on top of this type.
"""

from __future__ import annotations

import asyncio
from contextlib import AbstractAsyncContextManager
from types import TracebackType
from typing import Any, Generic, TypeVar, cast

ResourceT = TypeVar("ResourceT")

_LifespanStacks = dict[
    asyncio.Task[Any] | None,
    list[AbstractAsyncContextManager[ResourceT]],
]


class AsyncResourceLifecycle(Generic[ResourceT]):
    """Base contract for managers owning an async process-wide resource.

    Subclasses implement :attr:`is_connected`, :meth:`connect`,
    :meth:`disconnect` and :meth:`lifespan` (an async context manager that
    opens the resource on entry, yields it and closes it on exit). Because
    no ``__init__`` is required, existing subclasses can inherit this type
    without calling ``super().__init__()``.

    Supports both ``async with manager.lifespan() as resource:`` and
    ``async with manager as resource:``. Active context managers are
    tracked per instance and per running :class:`asyncio.Task`, so nested
    and concurrent entries each exit the context manager they entered.
    """

    def _lifespan_stacks(self) -> _LifespanStacks[ResourceT]:
        """Return this instance's per-task stack of entered lifespans.

        Stored lazily on ``self.__dict__`` so subclasses never have to
        call ``super().__init__()`` and there is no module-level state.

        Returns:
            _LifespanStacks[ResourceT]: Mapping from the current task to
            the context managers entered by that task on this instance.
        """
        existing = self.__dict__.get("_active_lifespans")
        if existing is None:
            created: _LifespanStacks[ResourceT] = {}
            self.__dict__["_active_lifespans"] = created
            return created
        return cast(_LifespanStacks[ResourceT], existing)

    @property
    def is_connected(self) -> bool:
        """Return whether the underlying resource is currently open.

        Returns:
            bool: ``True`` when the resource is connected or started.

        Raises:
            NotImplementedError: When a subclass does not override it.
        """
        raise NotImplementedError(f"{type(self).__name__} must implement is_connected.")

    async def connect(self) -> None:
        """Open the underlying resource.

        Raises:
            NotImplementedError: When a subclass does not override it.
        """
        raise NotImplementedError(f"{type(self).__name__} must implement connect().")

    async def disconnect(self) -> None:
        """Close the underlying resource and release its handles.

        Raises:
            NotImplementedError: When a subclass does not override it.
        """
        raise NotImplementedError(f"{type(self).__name__} must implement disconnect().")

    def lifespan(self) -> AbstractAsyncContextManager[ResourceT]:
        """Return the context manager that opens and closes the resource.

        Subclasses override this to connect on entry, yield the resource
        and disconnect on exit.

        Returns:
            AbstractAsyncContextManager[ResourceT]: The resource lifespan
            context manager.

        Raises:
            NotImplementedError: When a subclass does not override it.
        """
        raise NotImplementedError(
            f"{type(self).__name__} must implement lifespan() to manage a "
            "resource lifecycle.",
        )

    async def __aenter__(self) -> ResourceT:
        """Enter :meth:`lifespan` and return the yielded resource.

        Returns:
            ResourceT: The resource produced by :meth:`lifespan`.
        """
        manager = self.lifespan()
        resource = await manager.__aenter__()
        task = asyncio.current_task()
        self._lifespan_stacks().setdefault(task, []).append(manager)
        return resource

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool | None:
        """Exit the context manager entered by this task's ``__aenter__``.

        Args:
            exc_type (type[BaseException] | None): Exception class, if any.
            exc (BaseException | None): Exception instance, if any.
            tb (TracebackType | None): Traceback, if any.

        Returns:
            bool | None: The return value of ``lifespan().__aexit__``, or
            ``False`` if no active entry exists for this task.
        """
        stacks = self._lifespan_stacks()
        task = asyncio.current_task()
        stack = stacks.get(task)
        if not stack:
            return False
        manager = stack.pop()
        if not stack:
            del stacks[task]
        return await manager.__aexit__(exc_type, exc, tb)


__all__: list[str] = [
    "AsyncResourceLifecycle",
]
