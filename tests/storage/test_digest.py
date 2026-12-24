"""``read_file_digest``, ``file_digest`` and ``object_digest``."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest

import tempest_common.storage.digest as digest_mod
from tempest_common.storage import (
    LocalObjectStorageClient,
    file_digest,
    object_digest,
    read_file_digest,
)


class _CountingClient(LocalObjectStorageClient):
    """Counts how many times an object is opened."""

    calls: int = 0

    async def stream_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        chunk_size: int = 64 * 1024,
        offset: int = 0,
        length: int | None = None,
    ) -> AsyncIterator[bytes]:
        self.calls += 1
        return await super().stream_object(
            key, bucket=bucket, chunk_size=chunk_size, offset=offset, length=length
        )


@pytest.fixture(autouse=True)
def _empty_caches() -> Iterator[None]:
    """Start and finish every test with both process-wide caches empty."""
    digest_mod._file_cache.clear()
    digest_mod._object_cache.clear()
    yield
    digest_mod._file_cache.clear()
    digest_mod._object_cache.clear()


@pytest.fixture
def client(tmp_path: Path) -> _CountingClient:
    """Build a disk-backed client that counts reads."""
    return _CountingClient(
        tmp_path / "store",
        public_url="https://api.example.com",
        signing_secret="test-secret",
    )


class TestReadFileDigest:
    def test_streams_more_than_one_chunk(self, tmp_path: Path) -> None:
        data = b"model-weights" * 200_000
        path = tmp_path / "model.onnx"
        path.write_bytes(data)

        assert len(data) > digest_mod._CHUNK_SIZE
        expected = (hashlib.sha256(data).hexdigest(), len(data))
        assert read_file_digest(path) == expected
        assert read_file_digest(str(path)) == expected

    def test_an_empty_file_has_the_digest_of_nothing(self, tmp_path: Path) -> None:
        path = tmp_path / "empty"
        path.touch()
        assert read_file_digest(path) == (hashlib.sha256(b"").hexdigest(), 0)

    def test_a_rewritten_file_is_read_again(self, tmp_path: Path) -> None:
        path = tmp_path / "a.bin"
        path.write_bytes(b"one")
        first = read_file_digest(path)
        path.write_bytes(b"two!")
        assert read_file_digest(path) == (hashlib.sha256(b"two!").hexdigest(), 4)
        assert first != read_file_digest(path)

    def test_a_missing_file_raises_oserror(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            read_file_digest(tmp_path / "missing")


class TestFileDigest:
    async def test_streams_correct_sha_and_size(self, tmp_path: Path) -> None:
        data = b"artifact-bytes-" * 5000
        path = tmp_path / "a.bin"
        path.write_bytes(data)

        assert await file_digest(path) == (
            hashlib.sha256(data).hexdigest(),
            len(data),
        )

    async def test_the_first_digest_is_kept(self, tmp_path: Path) -> None:
        """Memoized by path: the reason the docstring asks for an immutable file."""
        path = tmp_path / "b.bin"
        path.write_bytes(b"hello world")
        first = await file_digest(path)
        path.write_bytes(b"changed")

        assert await file_digest(path) == first
        assert first == (hashlib.sha256(b"hello world").hexdigest(), 11)

    async def test_a_failed_read_is_not_cached(self, tmp_path: Path) -> None:
        path = tmp_path / "late.bin"
        with pytest.raises(FileNotFoundError):
            await file_digest(path)
        path.write_bytes(b"x")
        assert (await file_digest(path))[1] == 1


class TestObjectDigest:
    async def test_streams_and_memoizes(self, client: _CountingClient) -> None:
        data = b"model-weights-" * 5000
        await client.put_object("key", data, bucket="bucket")

        first = await object_digest(client, "bucket", "key")
        again = await object_digest(client, "bucket", "key")

        assert first == again == (hashlib.sha256(data).hexdigest(), len(data))
        assert client.calls == 1

    async def test_distinct_keys_are_not_shared(self, client: _CountingClient) -> None:
        await client.put_object("k1", b"aaa", bucket="bucket")
        await client.put_object("k2", b"aaa", bucket="bucket")

        await object_digest(client, "bucket", "k1")
        await object_digest(client, "bucket", "k2")

        assert client.calls == 2
