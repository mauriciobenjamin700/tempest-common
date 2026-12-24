"""Tests for ``spawn_background`` and ``run_periodically``."""

from __future__ import annotations

import asyncio
import gc
import logging
import math
from collections.abc import Callable
from datetime import timedelta

import pytest
from pydantic import BaseModel, Field

from tempest_common.context import clear_request_id, get_request_id, set_request_id
from tempest_common.lifecycle import background, run_periodically, spawn_background

LOGGER: str = "tempest_common.lifecycle"
TICK: float = 0.005


async def until(condition: Callable[[], bool]) -> None:
    """Wait for a condition, failing after two seconds.

    Args:
        condition (Callable[[], bool]): What to wait for.
    """
    async with asyncio.timeout(2):
        while not condition():
            await asyncio.sleep(TICK / 5)


class TestSpawnBackground:
    """One coroutine nobody awaits."""

    async def test_it_returns_the_task_with_its_result(self) -> None:
        async def answer() -> int:
            return 42

        task = spawn_background(answer(), label="answer")
        assert task.get_name() == "answer"
        assert await task == 42

    async def test_the_task_survives_the_garbage_collector(self) -> None:
        """The task waits on a future only its own frame knows.

        A task held by nobody forms a cycle the collector may take, which is
        what the plain ``create_task`` below shows.
        """
        ended: list[str] = []

        async def wait_forever(name: str) -> None:
            try:
                await asyncio.get_running_loop().create_future()
            finally:
                ended.append(name)

        asyncio.get_running_loop().create_task(wait_forever("plain"))
        spawn_background(wait_forever("spawned"), label="spawned")
        await asyncio.sleep(0)
        gc.collect()
        assert ended == ["plain"]

        [held] = [
            task
            for task in background._BACKGROUND_TASKS
            if task.get_name() == "spawned"
        ]
        held.cancel()
        await asyncio.wait({held})
        assert ended == ["plain", "spawned"]

    async def test_the_reference_is_dropped_at_the_end(self) -> None:
        async def nothing() -> None:
            """End right away."""

        task = spawn_background(nothing(), label="nothing")
        assert task in background._BACKGROUND_TASKS
        await task
        await asyncio.sleep(0)
        assert task not in background._BACKGROUND_TASKS

    async def test_the_exception_is_logged_with_the_label(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def fail() -> None:
            raise RuntimeError("gateway down")

        with caplog.at_level(logging.ERROR, logger=LOGGER):
            task = spawn_background(fail(), label="send receipt")
            await asyncio.wait({task})
            await asyncio.sleep(0)
        [record] = caplog.records
        assert record.getMessage() == "background task send receipt failed"
        assert record.__dict__["background_task"] == "send receipt"
        assert record.exc_info is not None
        assert str(record.exc_info[1]) == "gateway down"

    async def test_the_log_does_not_carry_a_refused_value(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        class Signup(BaseModel):
            password: str = Field(min_length=8)

        secret = "hunter2"

        async def fail() -> None:
            Signup.model_validate({"password": secret})

        with caplog.at_level(logging.ERROR, logger=LOGGER):
            await asyncio.wait({spawn_background(fail(), label="signup")})
            await asyncio.sleep(0)
        assert "string_too_short" in caplog.text
        assert secret not in caplog.text

    async def test_a_cancelled_task_logs_nothing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger=LOGGER):
            task = spawn_background(asyncio.sleep(60), label="slow")
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.wait({task})
            await asyncio.sleep(0)
        assert caplog.records == []

    async def test_the_request_id_goes_along(self) -> None:
        async def read() -> str | None:
            return get_request_id()

        token = set_request_id("req-42")
        try:
            task = spawn_background(read(), label="read")
        finally:
            clear_request_id(token)
        assert await task == "req-42"

    def test_without_a_loop_it_raises_and_closes_the_coroutine(self) -> None:
        async def nothing() -> None:
            """Never run."""

        coro = nothing()
        with pytest.raises(RuntimeError, match="no running event loop"):
            spawn_background(coro, label="nothing")
        assert coro.cr_frame is None


class TestRunPeriodically:
    """The same job, round after round."""

    async def test_it_repeats_from_the_start(self) -> None:
        rounds: list[int] = []

        async def job() -> None:
            rounds.append(1)

        async with run_periodically(job, every=TICK, label="job"):
            await until(lambda: len(rounds) >= 3)
        total = len(rounds)
        await asyncio.sleep(TICK * 4)
        assert len(rounds) == total

    async def test_the_first_round_can_wait_one_interval(self) -> None:
        rounds: list[int] = []

        async def job() -> None:
            rounds.append(1)

        async with run_periodically(
            job, every=timedelta(hours=1), label="job", run_on_start=False
        ):
            await asyncio.sleep(TICK * 4)
        assert rounds == []

        async with run_periodically(job, every=TICK, label="job", run_on_start=False):
            await until(lambda: len(rounds) >= 1)

    async def test_a_failed_round_is_logged_and_the_next_happens(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        rounds: list[int] = []

        async def job() -> None:
            rounds.append(1)
            if len(rounds) == 1:
                raise RuntimeError("database away")

        with caplog.at_level(logging.ERROR, logger=LOGGER):
            async with run_periodically(job, every=TICK, label="retention"):
                await until(lambda: len(rounds) >= 2)
        [record] = caplog.records
        assert "retention" in record.getMessage()
        assert record.__dict__["background_task"] == "retention"
        assert record.exc_info is not None
        assert str(record.exc_info[1]) == "database away"

    async def test_a_cancellation_inside_the_job_is_one_failed_round(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        rounds: list[int] = []

        async def job() -> None:
            rounds.append(1)
            if len(rounds) == 1:
                raise asyncio.CancelledError

        with caplog.at_level(logging.ERROR, logger=LOGGER):
            async with run_periodically(job, every=TICK, label="job"):
                await until(lambda: len(rounds) >= 2)
        assert len(caplog.records) == 1

    async def test_rounds_never_overlap(self) -> None:
        running = 0
        most = 0
        rounds = 0

        async def job() -> None:
            nonlocal running, most, rounds
            running += 1
            most = max(most, running)
            await asyncio.sleep(TICK * 3)
            running -= 1
            rounds += 1

        async with run_periodically(job, every=TICK / 5, label="slow job"):
            await until(lambda: rounds >= 3)
        assert most == 1

    async def test_leaving_cancels_and_waits_for_the_round(self) -> None:
        events: list[str] = []

        async def job() -> None:
            events.append("started")
            try:
                await asyncio.sleep(60)
            finally:
                await asyncio.sleep(TICK)
                events.append("cleaned up")

        async with run_periodically(job, every=60, label="job"):
            await until(lambda: events == ["started"])
        assert events == ["started", "cleaned up"]

    async def test_a_job_that_swallows_the_cancellation_still_stops(self) -> None:
        started = asyncio.Event()

        async def job() -> None:
            started.set()
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                return

        async with asyncio.timeout(2):
            async with run_periodically(job, every=60, label="job"):
                await started.wait()

    async def test_an_error_in_the_body_stops_the_job_and_goes_through(self) -> None:
        rounds: list[int] = []

        async def job() -> None:
            rounds.append(1)

        with pytest.raises(LookupError):
            async with run_periodically(job, every=TICK, label="job"):
                await until(lambda: len(rounds) >= 1)
                raise LookupError
        total = len(rounds)
        await asyncio.sleep(TICK * 4)
        assert len(rounds) == total

    async def test_leaving_logs_nothing(self, caplog: pytest.LogCaptureFixture) -> None:
        async def job() -> None:
            await asyncio.sleep(60)

        with caplog.at_level(logging.DEBUG, logger=LOGGER):
            async with run_periodically(job, every=1, label="job"):
                await asyncio.sleep(0)
            await asyncio.sleep(0)
        assert caplog.records == []

    @pytest.mark.parametrize("every", [0, -1, timedelta(0), math.nan])
    async def test_an_interval_that_is_not_positive_is_refused(
        self, every: timedelta | float
    ) -> None:
        async def job() -> None:
            """Never run."""

        with pytest.raises(ValueError, match="every must be positive"):
            async with run_periodically(job, every=every, label="job"):
                pass
