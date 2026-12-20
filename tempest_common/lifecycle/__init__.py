"""Lifecycles for in-memory models and async process-wide resources.

:class:`ModelLifecycle` builds a model on first use, shares it between
threads, tracks when it was last used and releases it on demand.
:class:`AsyncResourceLifecycle` is the framework-free contract for async
resources opened and closed with ``connect`` / ``disconnect`` /
``lifespan`` / ``async with``.
"""

from tempest_common.lifecycle.model import ModelLifecycle as ModelLifecycle
from tempest_common.lifecycle.resource import (
    AsyncResourceLifecycle as AsyncResourceLifecycle,
)

__all__: list[str] = [
    "AsyncResourceLifecycle",
    "ModelLifecycle",
]
