"""Background work inside the event loop, with no broker.

:func:`spawn_background` starts a coroutine nobody awaits without losing it:
``asyncio`` keeps only a weak reference to a task, so one that is not stored
can be collected halfway, and its exception shows up, if at all, as ``Task
exception was never retrieved``. :func:`run_periodically` builds on it to
repeat a job while a context is open.

Both live in this process. Nothing survives a restart, and each worker process
runs its own; work that must not be lost or repeated belongs in a queue.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any, Final

from tempest_common.redaction import safe_exc_info

_LOGGER: Final[logging.Logger] = logging.getLogger("tempest_common.lifecycle")

_BACKGROUND_TASKS: Final[set[asyncio.Task[Any]]] = set()
"""Tasks still running, held so the event loop's weak reference is enough."""


def _log_failure(label: str, error: BaseException, message: str) -> None:
    """Log a failure under its label, without the data that caused it.

    Args:
        label (str): What was running.
        error (BaseException): What it raised.
        message (str): ``%s``-style template taking the label.
    """
    _LOGGER.error(
        message,
        label,
        exc_info=safe_exc_info(error),
        extra={"background_task": label},
    )


def spawn_background[ResultT](
    coro: Coroutine[Any, Any, ResultT],
    *,
    label: str,
) -> asyncio.Task[ResultT]:
    """Start a coroutine in the background, keeping it alive and its failure seen.

    The task is held until it ends. If it raises, the exception is logged at
    ``ERROR`` by the ``tempest_common.lifecycle`` logger with ``label`` in the
    message and in the ``background_task`` field; the traceback goes through
    :func:`~tempest_common.redaction.safe_exc_info`. A cancelled task logs
    nothing. The task copies the current context, so the request id of the
    caller is on its log lines.

    Args:
        coro (Coroutine[Any, Any, ResultT]): The coroutine to run.
        label (str): What it does, for the log. Also the task's name.

    Returns:
        asyncio.Task[ResultT]: The task, to cancel or await it. Storing it is
        not needed to keep it alive.

    Raises:
        RuntimeError: When there is no running event loop. The coroutine is
            closed first.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        coro.close()
        raise
    task = loop.create_task(coro, name=label)
    _BACKGROUND_TASKS.add(task)

    def finish(done: asyncio.Task[ResultT]) -> None:
        """Drop the reference and log what the task raised.

        Args:
            done (asyncio.Task[ResultT]): The finished task.
        """
        _BACKGROUND_TASKS.discard(done)
        if done.cancelled():
            return
        error = done.exception()
        if error is not None:
            _log_failure(label, error, "background task %s failed")

    task.add_done_callback(finish)
    return task


async def _repeat(
    job: Callable[[], Awaitable[object]],
    interval: float,
    label: str,
    run_on_start: bool,
    stopping: asyncio.Event,
) -> None:
    """Run ``job`` until ``stopping`` is set or the task is cancelled.

    A ``CancelledError`` that nobody asked of this task (the job awaited
    something that was cancelled) is one more failed round. A job that
    swallows the cancellation still ends the loop, through ``stopping``.

    Args:
        job (Callable[[], Awaitable[object]]): The work of one round.
        interval (float): Seconds between the end of a round and the next.
        label (str): What it does, for the log.
        run_on_start (bool): Whether the first round is immediate.
        stopping (asyncio.Event): Set when the context is closing.
    """
    if not run_on_start:
        await asyncio.sleep(interval)
    while not stopping.is_set():
        try:
            await job()
        except asyncio.CancelledError as error:
            current = asyncio.current_task()
            if stopping.is_set() or (current is not None and current.cancelling()):
                raise
            _log_failure(label, error, "periodic task %s failed, next round kept")
        except Exception as error:
            _log_failure(label, error, "periodic task %s failed, next round kept")
        if stopping.is_set():
            return
        await asyncio.sleep(interval)


@asynccontextmanager
async def run_periodically(
    job: Callable[[], Awaitable[object]],
    *,
    every: timedelta | float,
    label: str,
    run_on_start: bool = True,
) -> AsyncIterator[None]:
    """Repeat a job in the background while the context is open.

    Made for the lifespan of a service: open it **inside** the resources the
    job uses, and it is stopped before they are::

        async with database.lifespan():
            async with run_periodically(purge, every=timedelta(days=1),
                                        label="retention"):
                yield

    Rounds never overlap: ``every`` is the pause between the end of a round
    and the start of the next. A round that raises is logged with ``label``
    and the next one happens. Leaving the context cancels the round in
    progress and waits for it to finish.

    Each process runs its own copy. With several workers, or replicas, guard
    the job with a lock, or schedule it in a task queue.

    Args:
        job (Callable[[], Awaitable[object]]): Called with no argument on
            every round; what it returns is ignored.
        every (timedelta | float): The pause between rounds, a ``timedelta``
            or seconds.
        label (str): What the job does, for the log.
        run_on_start (bool): ``True`` runs the first round right away;
            ``False`` waits one interval first.

    Yields:
        None: While the job repeats.

    Raises:
        ValueError: When ``every`` is not positive.
    """
    interval = every.total_seconds() if isinstance(every, timedelta) else float(every)
    if not interval > 0:
        raise ValueError(f"every must be positive, got {every!r}")
    stopping = asyncio.Event()
    task = spawn_background(
        _repeat(job, interval, label, run_on_start, stopping), label=label
    )
    try:
        yield
    finally:
        stopping.set()
        task.cancel()
        await asyncio.wait({task})


__all__: list[str] = [
    "run_periodically",
    "spawn_background",
]
