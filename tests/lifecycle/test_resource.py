"""Tests for :class:`tempest_common.lifecycle.AsyncResourceLifecycle`."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest

from tempest_common.lifecycle import AsyncResourceLifecycle


class _FakeResource(AsyncResourceLifecycle[str]):
    """Concrete framework-free manager recording every lifecycle event."""

    def __init__(self, name: str, log: list[str], *, fail_enter: bool = False) -> None:
        self.name: str = name
        self.log: list[str] = log
        self.fail_enter: bool = fail_enter
        self._open: bool = False

    @property
    def is_connected(self) -> bool:
        return self._open

    async def connect(self) -> None:
        if self.fail_enter:
            self.log.append(f"fail {self.name}")
            raise RuntimeError(f"cannot open {self.name}")
        if not self._open:
            self._open = True
            self.log.append(f"open {self.name}")

    async def disconnect(self) -> None:
        if self._open:
            self._open = False
            self.log.append(f"close {self.name}")

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[str]:
        await self.connect()
        try:
            yield self.name
        finally:
            await self.disconnect()


class _IncompleteResource(AsyncResourceLifecycle[str]):
    """Subclass overriding nothing, to pin the abstract errors."""


class TestAsyncResourceLifecycle:
    """Framework-free opening, closing, state tracking and context manager."""

    async def test_async_with_opens_and_closes(self) -> None:
        log: list[str] = []
        resource = _FakeResource("db", log)
        assert resource.is_connected is False

        async with resource as value:
            assert value == "db"
            assert resource.is_connected is True
            assert log == ["open db"]

        assert resource.is_connected is False
        assert log == ["open db", "close db"]

    async def test_lifespan_context_manager_opens_and_closes(self) -> None:
        log: list[str] = []
        resource = _FakeResource("cache", log)

        async with resource.lifespan() as value:
            assert value == "cache"
            assert resource.is_connected is True

        assert resource.is_connected is False
        assert log == ["open cache", "close cache"]

    async def test_exception_inside_async_with_still_closes(self) -> None:
        log: list[str] = []
        resource = _FakeResource("db", log)

        with pytest.raises(ValueError, match="boom"):
            async with resource:
                assert resource.is_connected is True
                raise ValueError("boom")

        assert resource.is_connected is False
        assert log == ["open db", "close db"]

    async def test_failed_enter_leaves_no_active_stack_entry(self) -> None:
        log: list[str] = []
        resource = _FakeResource("db", log, fail_enter=True)

        with pytest.raises(RuntimeError, match="cannot open db"):
            async with resource:
                pytest.fail("body must not run")

        assert resource.is_connected is False
        assert log == ["fail db"]
        assert resource._lifespan_stacks() == {}

    async def test_nested_async_with_in_same_task(self) -> None:
        events: list[str] = []

        class _CountingResource(AsyncResourceLifecycle[int]):
            def __init__(self) -> None:
                self._depth: int = 0

            @property
            def is_connected(self) -> bool:
                return self._depth > 0

            async def connect(self) -> None:
                self._depth += 1
                events.append(f"enter {self._depth}")

            async def disconnect(self) -> None:
                events.append(f"exit {self._depth}")
                self._depth -= 1

            @asynccontextmanager
            async def lifespan(self) -> AsyncIterator[int]:
                await self.connect()
                try:
                    yield self._depth
                finally:
                    await self.disconnect()

        resource = _CountingResource()
        async with resource as outer:
            assert outer == 1
            async with resource as inner:
                assert inner == 2
                assert resource.is_connected is True
        assert resource.is_connected is False
        assert events == ["enter 1", "enter 2", "exit 2", "exit 1"]
        assert resource._lifespan_stacks() == {}

    async def test_concurrent_tasks_exit_their_own_lifespan(self) -> None:
        closed: list[str] = []
        first_entered = asyncio.Event()
        second_entered = asyncio.Event()
        release_first = asyncio.Event()

        class _TaggedResource(AsyncResourceLifecycle[str]):
            def __init__(self) -> None:
                self._counter: int = 0

            @property
            def is_connected(self) -> bool:
                return False

            async def connect(self) -> None:
                return None

            async def disconnect(self) -> None:
                return None

            @asynccontextmanager
            async def lifespan(self) -> AsyncIterator[str]:
                self._counter += 1
                tag = f"ctx-{self._counter}"
                try:
                    yield tag
                finally:
                    closed.append(tag)

        resource = _TaggedResource()

        async def task_one() -> None:
            async with resource as tag:
                assert tag == "ctx-1"
                first_entered.set()
                await release_first.wait()

        async def task_two() -> None:
            await first_entered.wait()
            async with resource as tag:
                assert tag == "ctx-2"
                second_entered.set()
            release_first.set()

        await asyncio.gather(task_one(), task_two())
        assert closed == ["ctx-2", "ctx-1"]
        assert resource._lifespan_stacks() == {}

    async def test_defaults_raise_not_implemented_naming_subclass(self) -> None:
        incomplete = _IncompleteResource()
        with pytest.raises(NotImplementedError, match="_IncompleteResource"):
            _ = incomplete.is_connected
        with pytest.raises(NotImplementedError, match="_IncompleteResource"):
            await incomplete.connect()
        with pytest.raises(NotImplementedError, match="_IncompleteResource"):
            await incomplete.disconnect()
        with pytest.raises(NotImplementedError, match="_IncompleteResource"):
            incomplete.lifespan()
        with pytest.raises(NotImplementedError, match="_IncompleteResource"):
            async with incomplete:
                pytest.fail("body must not run")
