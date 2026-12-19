"""Tests for the feature flags, ported from ``tempest_fastapi_sdk``.

The route gate (``make_flag_dependency``) is FastAPI and its tests stay in
the SDK.
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from tempest_common.flags import (
    CompositeFeatureFlagBackend,
    EnvFeatureFlagBackend,
    FeatureFlagBackend,
    FeatureFlags,
    MemoryFeatureFlagBackend,
    RedisFeatureFlagBackend,
    coerce_flag,
)

# --------------------------------------------------------------------------- #
# coerce_flag                                                                 #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1", True),
        ("true", True),
        ("TRUE", True),
        (" yes ", True),
        ("on", True),
        ("y", True),
        ("0", False),
        ("false", False),
        ("", False),
        ("nope", False),
    ],
)
def test_coerce_flag(value: str, expected: bool) -> None:
    """String values map to the expected boolean."""
    assert coerce_flag(value) is expected


# --------------------------------------------------------------------------- #
# FeatureFlags over MemoryFeatureFlagBackend                                  #
# --------------------------------------------------------------------------- #


async def test_is_enabled_and_default() -> None:
    """Unset flags use the service default; set flags win."""
    flags = FeatureFlags(MemoryFeatureFlagBackend({"a": True}))
    assert await flags.is_enabled("a") is True
    assert await flags.is_enabled("missing") is False
    assert await flags.is_enabled("missing", default=True) is True


async def test_enable_disable_set() -> None:
    """Toggling persists through the backend."""
    flags = FeatureFlags(MemoryFeatureFlagBackend())
    await flags.enable("x")
    assert await flags.is_enabled("x") is True
    await flags.disable("x")
    assert await flags.is_enabled("x") is False
    await flags.set("x", True)
    assert await flags.is_enabled("x") is True


async def test_service_default_true() -> None:
    """A service default of True flips unknown flags on."""
    flags = FeatureFlags(MemoryFeatureFlagBackend(), default=True)
    assert await flags.is_enabled("unknown") is True


async def test_all_returns_mapping() -> None:
    """``all`` returns every known flag."""
    flags = FeatureFlags(MemoryFeatureFlagBackend({"a": True, "b": False}))
    assert await flags.all() == {"a": True, "b": False}


# --------------------------------------------------------------------------- #
# EnvFeatureFlagBackend                                                       #
# --------------------------------------------------------------------------- #


async def test_env_backend_reads_prefixed_vars() -> None:
    """Env flags map ``new_checkout`` -> ``FEATURE_NEW_CHECKOUT``."""
    env = {"FEATURE_NEW_CHECKOUT": "true", "FEATURE_OLD": "0", "OTHER": "1"}
    backend = EnvFeatureFlagBackend(environ=env)
    assert await backend.get("new_checkout") is True
    assert await backend.get("old") is False
    assert await backend.get("absent") is None
    assert await backend.all() == {"new_checkout": True, "old": False}


async def test_env_backend_is_read_only() -> None:
    """Setting an env flag raises (static config)."""
    backend = EnvFeatureFlagBackend(environ={})
    with pytest.raises(NotImplementedError):
        await backend.set("x", True)


# --------------------------------------------------------------------------- #
# CompositeFeatureFlagBackend                                                 #
# --------------------------------------------------------------------------- #


async def test_composite_first_non_none_wins() -> None:
    """The higher-priority backend overrides the lower one."""
    redis_like = MemoryFeatureFlagBackend({"x": True})
    env = EnvFeatureFlagBackend(environ={"FEATURE_X": "false", "FEATURE_Y": "true"})
    composite = CompositeFeatureFlagBackend([redis_like, env])
    assert await composite.get("x") is True  # redis override
    assert await composite.get("y") is True  # env default
    assert await composite.get("z") is None


async def test_composite_set_skips_read_only() -> None:
    """Writes fall through to the first writable backend."""
    env = EnvFeatureFlagBackend(environ={})
    mem = MemoryFeatureFlagBackend()
    composite = CompositeFeatureFlagBackend([env, mem])
    await composite.set("x", True)
    assert await mem.get("x") is True


async def test_composite_merges_all_with_priority() -> None:
    """``all`` merges layers with the higher-priority backend winning."""
    high = MemoryFeatureFlagBackend({"shared": True})
    low = MemoryFeatureFlagBackend({"shared": False, "only_low": True})
    composite = CompositeFeatureFlagBackend([high, low])
    assert await composite.all() == {"shared": True, "only_low": True}


# --------------------------------------------------------------------------- #
# RedisFeatureFlagBackend (against a fake hash client)                        #
# --------------------------------------------------------------------------- #


class _FakeHashRedis:
    """Minimal async Redis hash fake (hget / hset / hgetall)."""

    def __init__(self) -> None:
        self._hashes: dict[str, dict[str, str]] = {}

    async def hget(self, name: str, key: str) -> str | None:
        return self._hashes.get(name, {}).get(key)

    async def hset(self, name: str, key: str, value: str) -> int:
        self._hashes.setdefault(name, {})[key] = value
        return 1

    async def hgetall(self, name: str) -> dict[str, str]:
        return dict(self._hashes.get(name, {}))


async def test_redis_backend_roundtrip() -> None:
    """The Redis backend stores and reads flags from a hash."""
    backend = RedisFeatureFlagBackend(_FakeHashRedis(), key="ff")
    assert await backend.get("x") is None
    await backend.set("x", True)
    await backend.set("y", False)
    assert await backend.get("x") is True
    assert await backend.get("y") is False
    assert await backend.all() == {"x": True, "y": False}


class _BytesHashRedis:
    """Async hash fake that answers ``bytes``, as redis-py does by default.

    A client built without ``decode_responses=True`` resolves every field and
    value as ``bytes``; the ``str`` fake above never reaches that branch.
    """

    def __init__(self) -> None:
        self._hashes: dict[bytes, dict[bytes, bytes]] = {}

    async def hget(self, name: str, key: str) -> bytes | None:
        return self._hashes.get(name.encode(), {}).get(key.encode())

    async def hset(self, name: str, key: str, value: str) -> int:
        self._hashes.setdefault(name.encode(), {})[key.encode()] = value.encode()
        return 1

    async def hgetall(self, name: str) -> Mapping[str | bytes, str | bytes]:
        return dict(self._hashes.get(name.encode(), {}))


async def test_redis_backend_decodes_bytes() -> None:
    """A client without ``decode_responses`` hands back ``bytes``."""
    backend = RedisFeatureFlagBackend(_BytesHashRedis(), key="ff")

    assert await backend.get("x") is None
    await backend.set("x", True)
    await backend.set("y", False)

    assert await backend.get("x") is True
    assert await backend.get("y") is False
    assert await backend.all() == {"x": True, "y": False}


def test_every_backend_satisfies_the_protocol() -> None:
    """The runtime-checkable protocol accepts the four shipped backends."""
    backends: list[object] = [
        MemoryFeatureFlagBackend(),
        EnvFeatureFlagBackend(environ={}),
        RedisFeatureFlagBackend(_BytesHashRedis()),
        CompositeFeatureFlagBackend([]),
    ]
    assert all(isinstance(backend, FeatureFlagBackend) for backend in backends)


async def test_per_call_default_overrides_the_service_default() -> None:
    """``is_enabled(default=...)`` wins over the service default when unset."""
    flags = FeatureFlags(MemoryFeatureFlagBackend(), default=False)
    assert await flags.is_enabled("x", default=True) is True
    assert await flags.is_enabled("x") is False


async def test_composite_without_a_writable_layer_refuses() -> None:
    """A composite of read-only layers raises instead of dropping the write."""
    composite = CompositeFeatureFlagBackend([EnvFeatureFlagBackend(environ={})])
    with pytest.raises(NotImplementedError, match="no writable backend"):
        await composite.set("x", True)
