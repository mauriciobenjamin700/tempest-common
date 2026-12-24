"""Lifecycles for in-memory models, async resources and background tasks.

:class:`ModelLifecycle` builds a model on first use, shares it between
threads, tracks when it was last used and releases it on demand.
:class:`AsyncResourceLifecycle` is the framework-free contract for async
resources opened and closed with ``connect`` / ``disconnect`` /
``lifespan`` / ``async with``. :func:`spawn_background` starts a task without
losing it or its exception, and :func:`run_periodically` repeats a job while a
context is open.
"""

from tempest_common.lifecycle.background import run_periodically as run_periodically
from tempest_common.lifecycle.background import spawn_background as spawn_background
from tempest_common.lifecycle.model import ModelLifecycle as ModelLifecycle
from tempest_common.lifecycle.resource import (
    AsyncResourceLifecycle as AsyncResourceLifecycle,
)

__all__: list[str] = [
    "AsyncResourceLifecycle",
    "ModelLifecycle",
    "run_periodically",
    "spawn_background",
]
