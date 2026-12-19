"""Feature flags: env, memory and Redis backends, layered, behind a service.

The framework-free half of ``tempest_fastapi_sdk.flags``. The route gate
(``make_flag_dependency``) depends on FastAPI and stays in the SDK; it wraps
the :class:`FeatureFlags` defined here.
"""

from tempest_common.flags.backends import (
    CompositeFeatureFlagBackend as CompositeFeatureFlagBackend,
)
from tempest_common.flags.backends import (
    EnvFeatureFlagBackend as EnvFeatureFlagBackend,
)
from tempest_common.flags.backends import (
    FeatureFlagBackend as FeatureFlagBackend,
)
from tempest_common.flags.backends import (
    MemoryFeatureFlagBackend as MemoryFeatureFlagBackend,
)
from tempest_common.flags.backends import (
    RedisFeatureFlagBackend as RedisFeatureFlagBackend,
)
from tempest_common.flags.backends import coerce_flag as coerce_flag
from tempest_common.flags.service import FeatureFlags as FeatureFlags

__all__: list[str] = [
    "CompositeFeatureFlagBackend",
    "EnvFeatureFlagBackend",
    "FeatureFlagBackend",
    "FeatureFlags",
    "MemoryFeatureFlagBackend",
    "RedisFeatureFlagBackend",
    "coerce_flag",
]
