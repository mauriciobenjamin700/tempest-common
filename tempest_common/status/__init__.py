"""Allowed status changes of an entity, declared as a table.

:class:`StatusTransitions` answers whether a change is allowed, which ones
come next and which status is terminal, and raises the exception of your
domain (:class:`InvalidStatusTransitionError` by default) on a refused one.
"""

from tempest_common.status.transitions import (
    InvalidStatusTransitionError as InvalidStatusTransitionError,
)
from tempest_common.status.transitions import StatusTransitions as StatusTransitions

__all__: list[str] = [
    "InvalidStatusTransitionError",
    "StatusTransitions",
]
