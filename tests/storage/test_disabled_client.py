"""``AsyncS3Client(enabled=False)`` refuses every operation with 503."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from tempest_common.storage import (
    AsyncS3Client,
    IntegrationDisabledError,
    PutObjectItem,
)

Operation = Callable[[AsyncS3Client], Awaitable[Any]]


async def call_stream(client: AsyncS3Client) -> Any:
    return await client.stream_object("a.txt")


async def unread_stream() -> AsyncIterator[bytes]:
    pytest.fail("a disabled client read the stream")
    yield b""


OPERATIONS: dict[str, Operation] = {
    "bucket_exists": lambda c: c.bucket_exists(),
    "ensure_bucket": lambda c: c.ensure_bucket(),
    "list_buckets": lambda c: c.list_buckets(),
    "remove_bucket": lambda c: c.remove_bucket(),
    "put_object": lambda c: c.put_object("a.txt", b"x"),
    "fput_object": lambda c: c.fput_object("a.txt", Path("missing.txt")),
    "get_object_bytes": lambda c: c.get_object_bytes("a.txt"),
    "fget_object": lambda c: c.fget_object("a.txt", Path("out.txt")),
    "stream_object": call_stream,
    "stat_object": lambda c: c.stat_object("a.txt"),
    "list_objects": lambda c: c.list_objects("p/"),
    "remove_object": lambda c: c.remove_object("a.txt"),
    "remove_objects": lambda c: c.remove_objects(["a.txt"]),
    "copy_object": lambda c: c.copy_object("a.txt", "b.txt"),
    "presigned_get_url": lambda c: c.presigned_get_url("a.txt"),
    "presigned_put_url": lambda c: c.presigned_put_url("a.txt"),
    "presigned_post_policy": lambda c: c.presigned_post_policy("a.txt", max_bytes=10),
    "presigned_get_urls": lambda c: c.presigned_get_urls(
        ["a.txt"], expires=timedelta(minutes=1)
    ),
    "put_objects": lambda c: c.put_objects([PutObjectItem(key="a.txt", data=b"x")]),
    "get_objects_bytes": lambda c: c.get_objects_bytes(["a.txt"]),
    "write_stream": lambda c: c.write_stream("a.txt", unread_stream()),
}


def disabled_client() -> AsyncS3Client:
    return AsyncS3Client(
        endpoint="localhost:9000",
        access_key="minioadmin",
        secret_key="minioadmin",
        enabled=False,
    )


def test_operations_cover_the_public_surface() -> None:
    public = {
        name
        for klass in AsyncS3Client.__mro__
        if klass is not object
        for name in vars(klass)
        if not name.startswith("_") and callable(getattr(AsyncS3Client, name))
    }
    assert public == set(OPERATIONS)


@pytest.mark.parametrize("name", sorted(OPERATIONS))
async def test_every_operation_refuses_with_503(name: str) -> None:
    client = disabled_client()
    with pytest.raises(IntegrationDisabledError) as error:
        await OPERATIONS[name](client)
    assert error.value.status_code == 503
    assert error.value.code == "INTEGRATION_DISABLED"
    assert error.value.details == {"integration": "storage"}
    assert error.value.integration == "storage"


def test_the_raw_client_attribute_refuses_too() -> None:
    with pytest.raises(IntegrationDisabledError):
        _ = disabled_client().client


def test_builds_without_the_s3_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "minio", None)
    client = disabled_client()
    assert client.enabled is False
    with pytest.raises(ImportError, match="tempest-common\\[s3\\]"):
        AsyncS3Client(endpoint="h", access_key="a", secret_key="s")
    with pytest.raises(ImportError, match="tempest-fastapi-sdk\\[s3\\]"):
        AsyncS3Client(endpoint="h", access_key="a", secret_key="s")


def test_enabled_client_keeps_its_minio() -> None:
    client = AsyncS3Client(endpoint="h:9000", access_key="a", secret_key="s")
    assert client.enabled is True
    assert client.client is client._presign_client
