"""``ObjectUploadStorage`` over the local and the S3 client."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path

import pytest

from tempest_common.errors import PayloadTooLargeError
from tempest_common.media import InvalidFileTypeError
from tempest_common.storage import (
    ObjectStorageClient,
    ObjectUploadStorage,
    StorageError,
    StorageUnavailableError,
    UploadResult,
)
from tests.storage._s3_fakes import fake_s3_client, local_client


@pytest.fixture(params=["local", "s3"])
def client(request: pytest.FixtureRequest, tmp_path: Path) -> ObjectStorageClient:
    if request.param == "local":
        return local_client(tmp_path)
    return fake_s3_client()[0]


class _Source:
    """A chunk stream that counts how many chunks were pulled."""

    def __init__(self, *parts: bytes) -> None:
        self.parts: tuple[bytes, ...] = parts
        self.pulled: int = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for part in self.parts:
            self.pulled += 1
            yield part


async def test_writes_to_the_bucket_with_a_signed_url(
    client: ObjectStorageClient,
) -> None:
    storage = ObjectUploadStorage(client, bucket="models")
    result = await storage.write_stream(
        "a/b.onnx",
        aiter(_Source(b"abc", b"de")),
        content_type="application/octet-stream",
        metadata={"version": "3"},
    )
    assert result == UploadResult(key="a/b.onnx", size=5, path=None, url=result.url)
    assert result.url is not None
    assert "a/b.onnx" in result.url
    assert await client.list_objects(bucket="models") == ["a/b.onnx"]
    assert await client.bucket_exists() is False
    stat = await client.stat_object("a/b.onnx", bucket="models")
    assert (stat.size, stat.metadata) == (5, {"version": "3"})


async def test_validator_sees_only_the_first_chunk(client: ObjectStorageClient) -> None:
    seen: list[bytes] = []

    def accept(chunk: bytes) -> bool:
        seen.append(chunk)
        return True

    storage = ObjectUploadStorage(client)
    await storage.write_stream("a", aiter(_Source(b"1", b"2")), validator=accept)
    assert seen == [b"1"]


async def test_a_refused_first_chunk_leaves_the_store_alone(
    client: ObjectStorageClient,
) -> None:
    storage = ObjectUploadStorage(client)
    await client.put_object("kept", b"old")
    source = _Source(b"MZ", b"rest")
    for key in ("new", "kept"):
        with pytest.raises(InvalidFileTypeError) as caught:
            await storage.write_stream(key, aiter(source), validator=lambda _: False)
        assert caught.value.details == {"reason": "validator rejected first chunk"}
    assert source.pulled == 2
    assert await client.list_objects() == ["kept"]
    assert (await client.stat_object("kept")).size == 3


async def test_an_oversized_payload_leaves_the_store_alone(
    client: ObjectStorageClient,
) -> None:
    await client.ensure_bucket()
    storage = ObjectUploadStorage(client)
    source = _Source(b"123", b"456", b"789")
    with pytest.raises(PayloadTooLargeError) as caught:
        await storage.write_stream("a", aiter(source), max_size_bytes=5)
    assert caught.value.details == {"max_size_bytes": 5}
    assert source.pulled == 2
    assert await client.list_objects() == []


async def test_a_refused_local_upload_leaves_no_temporary_file(tmp_path: Path) -> None:
    storage = ObjectUploadStorage(local_client(tmp_path))
    with pytest.raises(PayloadTooLargeError):
        await storage.write_stream("a", aiter(_Source(b"123")), max_size_bytes=1)
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


async def test_exists_and_delete(client: ObjectStorageClient) -> None:
    storage = ObjectUploadStorage(client)
    assert await storage.exists("a") is False
    assert await storage.delete("a") is False
    await storage.write_stream("a", aiter(_Source(b"x")))
    assert await storage.exists("a") is True
    assert await storage.delete("a") is True
    assert await storage.exists("a") is False


@pytest.mark.parametrize("error", [StorageUnavailableError(), StorageError()])
async def test_exists_lets_other_errors_through(
    client: ObjectStorageClient,
    error: StorageError,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def failing(key: str, *, bucket: str | None = None) -> None:
        raise error

    monkeypatch.setattr(client, "stat_object", failing)
    storage = ObjectUploadStorage(client)
    with pytest.raises(StorageError) as caught:
        await storage.exists("a")
    assert caught.value is error
    with pytest.raises(StorageError):
        await storage.delete("a")


async def test_exists_refuses_an_unsafe_local_key(tmp_path: Path) -> None:
    storage = ObjectUploadStorage(local_client(tmp_path))
    with pytest.raises(ValueError, match="key"):
        await storage.exists("../etc/passwd")


async def test_presigned_url_carries_the_lifetime() -> None:
    client, _ = fake_s3_client()
    storage = ObjectUploadStorage(client, bucket="models")
    assert (
        await storage.presigned_url("a", expires=timedelta(minutes=2))
        == "https://fake.minio/models/a?op=GET&exp=120"
    )


async def test_a_callable_is_asked_on_every_operation(tmp_path: Path) -> None:
    clients: list[ObjectStorageClient] = []
    storage = ObjectUploadStorage(lambda: clients[-1])
    with pytest.raises(IndexError):
        await storage.exists("a")
    clients.append(local_client(tmp_path / "first"))
    await storage.write_stream("a", aiter(_Source(b"x")))
    assert storage.client is clients[0]
    clients.append(local_client(tmp_path / "second"))
    assert await storage.exists("a") is False
