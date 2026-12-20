"""Tests for tempest_common.cache.AsyncRedisManager."""

from __future__ import annotations

import builtins

import pytest

from tempest_common.cache import AsyncRedisManager
from tempest_common.lifecycle import AsyncResourceLifecycle

fakeredis = pytest.importorskip("fakeredis")


@pytest.fixture
async def manager() -> AsyncRedisManager:
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    mgr = AsyncRedisManager("redis://fake:6379/0")
    mgr._client = fake
    return mgr


class TestAsyncRedisManager:
    def test_inherits_async_resource_lifecycle(self) -> None:
        mgr = AsyncRedisManager("redis://nowhere:6379/0")
        assert isinstance(mgr, AsyncResourceLifecycle)
        assert mgr.is_connected is False

    def test_client_raises_when_not_connected(self) -> None:
        mgr = AsyncRedisManager("redis://nowhere:6379/0")
        with pytest.raises(RuntimeError):
            _ = mgr.client

    async def test_set_get_round_trip(self, manager: AsyncRedisManager) -> None:
        assert manager.is_connected is True
        await manager.client.set("k", "v")
        assert await manager.client.get("k") == "v"

    async def test_health_check_returns_true_on_ping(
        self, manager: AsyncRedisManager
    ) -> None:
        assert await manager.health_check() is True

    async def test_get_client_context_yields_client(
        self, manager: AsyncRedisManager
    ) -> None:
        async with manager.get_client_context() as client:
            await client.set("ctx", "ok")
            assert await client.get("ctx") == "ok"

    async def test_client_dependency_yields_client(
        self, manager: AsyncRedisManager
    ) -> None:
        gen = manager.client_dependency()
        client = await gen.__anext__()
        await client.set("dep", "ok")
        assert await client.get("dep") == "ok"

    async def test_missing_redis_mentions_both_extras(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real_import = builtins.__import__

        def block_redis(name: str, *args: object, **kwargs: object) -> object:
            if name == "redis" or name.startswith("redis."):
                raise ImportError("no redis")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", block_redis)
        mgr = AsyncRedisManager("redis://nowhere:6379/0")
        with pytest.raises(ImportError) as exc_info:
            await mgr.connect()
        message = str(exc_info.value)
        assert "tempest-common[redis]" in message
        assert "tempest-fastapi-sdk[cache]" in message


class _FakeRedisModule:
    """Stand-in for ``redis.asyncio`` handing out a fresh fake per connect."""

    def __init__(self) -> None:
        self.built: list[object] = []

    @property
    def Redis(self) -> type:  # noqa: N802
        """Return a namespace exposing ``from_url``."""
        built = self.built

        class _Factory:
            @staticmethod
            def from_url(url: str, **kwargs: object) -> object:
                client = fakeredis.aioredis.FakeRedis(decode_responses=True)
                built.append(client)
                return client

        return _Factory


@pytest.fixture
def reconnectable(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[AsyncRedisManager, _FakeRedisModule]:
    module = _FakeRedisModule()
    monkeypatch.setattr(
        "tempest_common.cache.redis_manager._require_redis",
        lambda: module,
    )
    return AsyncRedisManager("redis://fake:6379/0"), module


class TestLifespanAndAsyncWith:
    async def test_async_with_connects_and_disconnects(
        self,
        reconnectable: tuple[AsyncRedisManager, _FakeRedisModule],
    ) -> None:
        mgr, _ = reconnectable
        assert mgr.is_connected is False
        async with mgr as client:
            assert mgr.is_connected is True
            assert client is mgr.client
            await client.set("k", "v")
            assert await client.get("k") == "v"
        assert mgr.is_connected is False
        with pytest.raises(RuntimeError):
            _ = mgr.client

    async def test_lifespan_connects_and_disconnects(
        self,
        reconnectable: tuple[AsyncRedisManager, _FakeRedisModule],
    ) -> None:
        mgr, _ = reconnectable
        async with mgr.lifespan() as client:
            assert mgr.is_connected is True
            assert client is mgr.client
        assert mgr.is_connected is False


class TestClientProxy:
    def test_readable_before_connect(self) -> None:
        mgr = AsyncRedisManager("redis://nowhere:6379/0")
        proxy = mgr.client_proxy
        assert proxy is not None

    def test_same_object_every_time(self) -> None:
        mgr = AsyncRedisManager("redis://nowhere:6379/0")
        assert mgr.client_proxy is mgr.client_proxy

    def test_command_before_connect_raises(self) -> None:
        mgr = AsyncRedisManager("redis://nowhere:6379/0")
        with pytest.raises(RuntimeError):
            _ = mgr.client_proxy.get

    async def test_forwards_to_the_live_client(
        self, manager: AsyncRedisManager
    ) -> None:
        await manager.client_proxy.set("k", "v")
        assert await manager.client.get("k") == "v"

    async def test_survives_a_reconnect(
        self,
        reconnectable: tuple[AsyncRedisManager, _FakeRedisModule],
    ) -> None:
        mgr, module = reconnectable
        proxy = mgr.client_proxy

        await mgr.connect()
        stale = mgr.client
        await mgr.disconnect()
        await mgr.connect()

        assert mgr.client is not stale
        assert len(module.built) == 2

        await proxy.set("after", "reconnect")
        assert await mgr.client.get("after") == "reconnect"
        assert await stale.get("after") is None

    async def test_repr_names_the_url(self) -> None:
        mgr = AsyncRedisManager("redis://nowhere:6379/0")
        assert "redis://nowhere:6379/0" in repr(mgr.client_proxy)
