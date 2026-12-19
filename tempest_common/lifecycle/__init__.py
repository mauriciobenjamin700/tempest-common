"""Lazily-built, thread-safe lifecycle of one in-memory model.

:class:`ModelLifecycle` builds the model on first use, shares it between
threads, tracks when it was last used and releases it on demand.
"""

from tempest_common.lifecycle.model import ModelLifecycle as ModelLifecycle

__all__: list[str] = [
    "ModelLifecycle",
]
