"""``ensure_bucket`` on disk and ``write_stream`` on S3, the two late halves."""

from __future__ import annotations

import asyncio
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from tempest_common.errors import PayloadTooLargeError
from tempest_common.storage import (
    AsyncS3Client,
    IntegrationDisabledError,
    LocalObjectStorageClient,
    ObjectStorageClient,
    StorageError,
)
from tempest_common.storage._s3_stream import _SPOOL_MEMORY_BYTES
from tests.storage._s3_fakes import fake_s3_client, local_client, refusal


@pytest.fixture(params=["local", "s3"])
def client(request: pytest.FixtureRequest, tmp_path: Path) -> ObjectStorageClient:
    if request.param == "local":
        return local_client(tmp_path)
    return fake_s3_client()[0]


async def _chunks(*parts: bytes) -> AsyncIterator[bytes]:
    for part in parts:
        yield part


async def _read(client: ObjectStorageClient, key: str) -> bytes:
    return b"".join([part async for part in await client.stream_object(key)])


class TestBuckets:
    async def test_ensure_bucket_creates_once(
        self, client: ObjectStorageClient
    ) -> None:
        assert await client.bucket_exists() is False
        assert await client.ensure_bucket() is True
        assert await client.bucket_exists() is True
        assert await client.ensure_bucket() is False
        assert await client.list_objects() == []

    async def test_a_named_bucket_is_its_own(self, client: ObjectStorageClient) -> None:
        assert await client.ensure_bucket("models") is True
        assert await client.bucket_exists("models") is True
        assert await client.bucket_exists() is False

    async def test_concurrent_callers_create_it_once(
        self, client: ObjectStorageClient
    ) -> None:
        answers = await asyncio.gather(*(client.ensure_bucket() for _ in range(8)))
        assert sorted(answers) == [False] * 7 + [True]

    async def test_s3_losing_the_creation_race_is_not_an_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, fake = fake_s3_client()
        create = fake.make_bucket

        def beaten(bucket: str, location: str | None = None) -> None:
            create(bucket)
            create(bucket, location)

        monkeypatch.setattr(fake, "make_bucket", beaten)
        assert await client.ensure_bucket() is False
        assert await client.bucket_exists() is True

    async def test_s3_refusing_to_create_is_an_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, fake = fake_s3_client()

        def taken(bucket: str, location: str | None = None) -> None:
            del location
            raise refusal("BucketAlreadyExists", f"/{bucket}")

        monkeypatch.setattr(fake, "make_bucket", taken)
        with pytest.raises(StorageError) as caught:
            await client.ensure_bucket()
        assert caught.value.s3_code == "BucketAlreadyExists"

    async def test_local_bucket_is_a_directory(self, tmp_path: Path) -> None:
        store = local_client(tmp_path)
        await store.ensure_bucket("models")
        assert (tmp_path / "objects" / "models").is_dir()
        assert await store.list_buckets() == ["models"]

    async def test_local_bucket_exists_after_the_first_object(
        self, tmp_path: Path
    ) -> None:
        store = local_client(tmp_path)
        await store.put_object("a.txt", b"x")
        assert await store.ensure_bucket() is False

    async def test_local_keeps_the_name_rules(self, tmp_path: Path) -> None:
        store = local_client(tmp_path)
        for name in ("..", "a/b", "../../escape"):
            with pytest.raises(ValueError, match="bucket"):
                await store.ensure_bucket(name)
            with pytest.raises(ValueError, match="bucket"):
                await store.bucket_exists(name)

    async def test_a_file_in_the_way_is_an_error(self, tmp_path: Path) -> None:
        store = local_client(tmp_path)
        (tmp_path / "objects" / "models").write_bytes(b"")
        with pytest.raises(FileExistsError):
            await store.ensure_bucket("models")

    async def test_disabled_local_client_refuses(self, tmp_path: Path) -> None:
        store = LocalObjectStorageClient(
            tmp_path / "off", public_url="https://a", signing_secret="s", enabled=False
        )
        with pytest.raises(IntegrationDisabledError):
            await store.ensure_bucket()
        with pytest.raises(IntegrationDisabledError):
            await store.bucket_exists()
        assert not (tmp_path / "off").exists()


class TestWriteStream:
    async def test_stores_bytes_type_and_metadata(
        self, client: ObjectStorageClient
    ) -> None:
        await client.ensure_bucket()
        etag = await client.write_stream(
            "a/b.txt",
            _chunks(b"hel", b"", b"lo"),
            content_type="text/plain",
            metadata={"origin": "test"},
        )
        assert etag
        assert '"' not in etag
        stat = await client.stat_object("a/b.txt")
        assert (stat.size, stat.content_type) == (5, "text/plain")
        assert stat.metadata == {"origin": "test"}
        assert await _read(client, "a/b.txt") == b"hello"

    async def test_empty_stream_is_an_empty_object(
        self, client: ObjectStorageClient
    ) -> None:
        await client.write_stream("empty", _chunks())
        assert (await client.stat_object("empty")).size == 0

    async def test_exactly_the_cap_is_accepted(
        self, client: ObjectStorageClient
    ) -> None:
        await client.write_stream("a", _chunks(b"12", b"34"), max_bytes=4)
        assert await _read(client, "a") == b"1234"

    async def test_over_the_cap_keeps_the_previous_object(
        self, client: ObjectStorageClient
    ) -> None:
        await client.put_object("a", b"old")
        with pytest.raises(PayloadTooLargeError) as caught:
            await client.write_stream("a", _chunks(b"12", b"345"), max_bytes=4)
        assert caught.value.details == {"max_size_bytes": 4}
        assert await _read(client, "a") == b"old"

    async def test_a_broken_stream_stores_nothing(
        self, client: ObjectStorageClient
    ) -> None:
        async def broken() -> AsyncIterator[bytes]:
            yield b"half"
            raise ConnectionResetError("client went away")

        await client.ensure_bucket()
        with pytest.raises(ConnectionResetError):
            await client.write_stream("a", broken())
        assert await client.list_objects() == []


class TestS3Spool:
    async def test_a_large_stream_goes_through_disk_and_leaves_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        rolled: list[bool] = []
        client, _ = fake_s3_client()
        put_object = client.put_object

        async def spying(key: str, data: Any, **options: Any) -> str:
            rolled.append(data._rolled)
            return await put_object(key, data, **options)

        monkeypatch.setattr(client, "put_object", spying)
        monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
        piece = b"x" * (_SPOOL_MEMORY_BYTES // 2)
        await client.write_stream("small", _chunks(piece))
        await client.write_stream("large", _chunks(piece, piece, piece))
        assert rolled == [False, True]
        assert (await client.stat_object("large")).size == 3 * len(piece)
        assert list(tmp_path.iterdir()) == []

    async def test_goes_to_the_named_bucket(self) -> None:
        client, fake = fake_s3_client()
        await client.write_stream("a", _chunks(b"x"), bucket="models")
        assert list(fake.buckets) == ["models"]


def test_the_fixture_covers_both_clients(client: ObjectStorageClient) -> None:
    assert isinstance(client, AsyncS3Client | LocalObjectStorageClient)
