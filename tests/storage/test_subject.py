"""``SubjectObjectStorage`` over a fake S3 client and over the local client."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path

import pytest

from tempest_common.storage import (
    AsyncS3Client,
    IntegrationDisabledError,
    LocalObjectStorageClient,
    SubjectErasureError,
    SubjectObjectStorage,
)
from tests.storage._s3_fakes import _FakeMinio


class _RangeIgnoringClient(LocalObjectStorageClient):
    """A store that answers a ``Range`` read with the whole object."""

    async def stream_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        chunk_size: int = 64 * 1024,
        offset: int = 0,
        length: int | None = None,
    ) -> AsyncIterator[bytes]:
        del offset, length
        return await super().stream_object(key, bucket=bucket, chunk_size=chunk_size)


def local_client(
    base: Path,
    factory: type[LocalObjectStorageClient] = LocalObjectStorageClient,
) -> LocalObjectStorageClient:
    """Build a disk-backed client under ``base``."""
    return factory(
        base, public_url="https://api.example.com", signing_secret="test-secret"
    )


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> _FakeMinio:
    """Patch ``minio.Minio`` so the client speaks to the fake."""
    instance = _FakeMinio()
    monkeypatch.setattr("minio.Minio", lambda *a, **k: instance)
    return instance


@pytest.fixture
def storage(fake: _FakeMinio) -> SubjectObjectStorage:
    """Build a subject storage on a fake-backed client."""
    del fake
    client = AsyncS3Client("fake:9000", "ak", "sk", default_bucket="media")
    return SubjectObjectStorage(client, prefix="/users/")


@pytest.fixture
def local(tmp_path: Path) -> SubjectObjectStorage:
    """Build a subject storage on a disk-backed client."""
    return SubjectObjectStorage(local_client(tmp_path), prefix="teens")


class TestKeys:
    def test_key_layout(self, storage: SubjectObjectStorage) -> None:
        assert storage.prefix == "users"
        assert storage.subject_prefix(42) == "users/42/"
        assert storage.key(42, "docs/rg.pdf") == "users/42/docs/rg.pdf"

    @pytest.mark.parametrize("subject", ["", ".", "..", "a/b"])
    def test_invalid_subject(self, storage: SubjectObjectStorage, subject: str) -> None:
        with pytest.raises(ValueError, match="subject_id"):
            storage.subject_prefix(subject)

    @pytest.mark.parametrize("name", ["", "/abs", "a//b", "../x", "a/./b", "a/"])
    def test_name_cannot_leave_prefix(
        self, storage: SubjectObjectStorage, name: str
    ) -> None:
        with pytest.raises(ValueError, match="name segment"):
            storage.key(1, name)

    @pytest.mark.parametrize("prefix", ["", "/", "a//b", "a/../b"])
    def test_invalid_prefix(self, prefix: str) -> None:
        with pytest.raises(ValueError, match="prefix segment"):
            SubjectObjectStorage(object(), prefix=prefix)  # type: ignore[arg-type]


class TestOverS3:
    async def test_put_names_presign(
        self, storage: SubjectObjectStorage, fake: _FakeMinio
    ) -> None:
        key = await storage.put(1, "a.txt", b"x")
        assert key == "users/1/a.txt"
        await storage.put(1, "sub/b.txt", b"y")
        assert fake.buckets["media"]["users/1/sub/b.txt"]._data == b"y"
        assert await storage.names(1) == ["a.txt", "sub/b.txt"]
        assert await storage.names(2) == []
        url = await storage.presign(1, "a.txt", expires=timedelta(minutes=5))
        assert url == "https://fake.minio/media/users/1/a.txt?op=GET&exp=300"

    async def test_delete_all_is_one_batch_and_spares_other_subjects(
        self, storage: SubjectObjectStorage, fake: _FakeMinio
    ) -> None:
        for name in ("a", "b", "c"):
            await storage.put(1, name, b"x")
        await storage.put(10, "a", b"x")
        await storage.put(2, "a", b"x")
        assert await storage.delete_all(1) == 3
        assert fake.batch_deletes == [["users/1/a", "users/1/b", "users/1/c"]]
        assert sorted(fake.buckets["media"]) == ["users/10/a", "users/2/a"]
        assert await storage.delete_all(1) == 0
        assert len(fake.batch_deletes) == 1

    async def test_delete_all_raises_with_refused_keys(
        self, storage: SubjectObjectStorage, fake: _FakeMinio
    ) -> None:
        await storage.put(1, "a", b"x")
        await storage.put(1, "b", b"x")
        fake.refuse.add("users/1/b")
        with pytest.raises(SubjectErasureError) as info:
            await storage.delete_all(1)
        assert info.value.subject_id == "1"
        assert [e.key for e in info.value.errors] == ["users/1/b"]
        assert "users/1/b (AccessDenied)" in str(info.value)
        assert list(fake.buckets["media"]) == ["users/1/b"]

    async def test_delete_one(
        self, storage: SubjectObjectStorage, fake: _FakeMinio
    ) -> None:
        await storage.put(1, "a", b"x")
        await storage.delete(1, "a")
        assert fake.buckets["media"] == {}
        assert fake.batch_deletes == []

    async def test_presign_put_signs_the_subject_key(
        self, storage: SubjectObjectStorage
    ) -> None:
        url = await storage.presign_put(1, "ev/a.jpg", expires=timedelta(minutes=5))
        default = await storage.presign_put(1, "ev/a.jpg")
        assert url == "https://fake.minio/media/users/1/ev/a.jpg?op=PUT&exp=300"
        assert default.endswith("exp=900")

    async def test_stat_reads_the_subject_key(
        self, storage: SubjectObjectStorage
    ) -> None:
        await storage.put(
            1,
            "a.jpg",
            b"12345",
            content_type="image/jpeg",
            metadata={"origin": "app"},
        )
        stat = await storage.stat(1, "a.jpg")
        assert (stat.bucket, stat.key, stat.size) == ("media", "users/1/a.jpg", 5)
        assert stat.content_type == "image/jpeg"
        assert stat.metadata == {"origin": "app"}

    async def test_read_with_max_bytes_sends_a_range(
        self, storage: SubjectObjectStorage, fake: _FakeMinio
    ) -> None:
        """Only ``max_bytes`` cross the wire: ``get_object`` gets the range."""
        await storage.put(1, "a.jpg", b"0123456789")
        assert await storage.read(1, "a.jpg", max_bytes=4) == b"0123"
        assert await storage.read(1, "a.jpg") == b"0123456789"
        assert fake.get_calls == [("users/1/a.jpg", 0, 4), ("users/1/a.jpg", 0, 0)]

    async def test_bucket_override(self, fake: _FakeMinio) -> None:
        client = AsyncS3Client("fake:9000", "ak", "sk", default_bucket="media")
        storage = SubjectObjectStorage(client, bucket="private")
        await storage.put("u", "a", b"x")
        assert list(fake.buckets) == ["private"]
        assert await storage.delete_all("u") == 1

    async def test_disabled_storage_refuses_with_503(self) -> None:
        client = AsyncS3Client(
            endpoint="localhost:9000",
            access_key="minioadmin",
            secret_key="minioadmin",
            enabled=False,
        )
        storage = SubjectObjectStorage(client, prefix="teens")

        with pytest.raises(IntegrationDisabledError) as put_error:
            await storage.presign_put(42, "a.jpg")
        with pytest.raises(IntegrationDisabledError):
            await storage.stat(42, "a.jpg")
        with pytest.raises(IntegrationDisabledError):
            await storage.read(42, "a.jpg", max_bytes=10)
        assert put_error.value.status_code == 503
        assert put_error.value.details == {"integration": "storage"}


class TestOverTheLocalClient:
    async def test_the_whole_subject_lifecycle(
        self, local: SubjectObjectStorage
    ) -> None:
        key = await local.put(7, "export.json", b"{}", content_type="application/json")
        assert key == "teens/7/export.json"
        await local.put(7, "photos/a.jpg", b"jpeg-bytes", content_type="image/jpeg")
        await local.put(70, "other.txt", b"x")

        assert await local.names(7) == ["export.json", "photos/a.jpg"]
        stat = await local.stat(7, "photos/a.jpg")
        assert (stat.size, stat.content_type) == (10, "image/jpeg")
        assert await local.read(7, "photos/a.jpg", max_bytes=4) == b"jpeg"
        assert "/teens/7/export.json?" in await local.presign(7, "export.json")
        assert "/teens/7/up.jpg?" in await local.presign_put(7, "up.jpg")

        await local.delete(7, "export.json")
        assert await local.delete_all(7) == 1
        assert await local.names(7) == []
        assert await local.names(70) == ["other.txt"]
        assert await local.delete_all(7) == 0

    @pytest.mark.parametrize("name", ["", "/abs", "../7/a.jpg", "a/../../7/x"])
    async def test_a_name_leaving_the_prefix_is_refused(
        self, local: SubjectObjectStorage, name: str
    ) -> None:
        with pytest.raises(ValueError, match="name segment"):
            await local.presign_put(42, name)
        with pytest.raises(ValueError, match="name segment"):
            await local.stat(42, name)
        with pytest.raises(ValueError, match="name segment"):
            await local.read(42, name)

    async def test_read_whole_and_capped(self, local: SubjectObjectStorage) -> None:
        await local.put(42, "a.bin", b"x" * 100)

        assert await local.read(42, "a.bin") == b"x" * 100
        assert await local.read(42, "a.bin", max_bytes=11) == b"x" * 11
        assert await local.read(42, "a.bin", max_bytes=500) == b"x" * 100

    async def test_limit_plus_one_detects_an_oversized_object(
        self, local: SubjectObjectStorage
    ) -> None:
        """The documented recipe: ``limit + 1`` bytes tell "too large" apart."""
        limit = 10
        await local.put(42, "fits.bin", b"a" * limit)
        await local.put(42, "big.bin", b"b" * 10_000)

        assert len(await local.read(42, "fits.bin", max_bytes=limit + 1)) == limit
        assert len(await local.read(42, "big.bin", max_bytes=limit + 1)) == limit + 1

    async def test_read_stops_at_max_bytes_when_the_store_ignores_range(
        self, tmp_path: Path
    ) -> None:
        """Memory stays bounded even if the store answers with everything."""
        client = local_client(tmp_path, _RangeIgnoringClient)
        storage = SubjectObjectStorage(client, prefix="teens")
        await storage.put(42, "big.bin", b"z" * (3 * 64 * 1024))

        assert await storage.read(42, "big.bin", max_bytes=10) == b"z" * 10

    @pytest.mark.parametrize("max_bytes", [0, -1])
    async def test_max_bytes_must_be_positive(
        self, local: SubjectObjectStorage, max_bytes: int
    ) -> None:
        with pytest.raises(ValueError, match="max_bytes"):
            await local.read(42, "a.bin", max_bytes=max_bytes)

    async def test_a_missing_object_is_a_file_not_found(
        self, local: SubjectObjectStorage
    ) -> None:
        with pytest.raises(FileNotFoundError, match=r"teens/42/a\.jpg"):
            await local.stat(42, "a.jpg")
        with pytest.raises(FileNotFoundError):
            await local.read(42, "a.jpg", max_bytes=5)

    async def test_another_subject_is_never_read(
        self, local: SubjectObjectStorage
    ) -> None:
        await local.put(7, "a.jpg", b"seven")

        with pytest.raises(FileNotFoundError):
            await local.read(77, "a.jpg")
        assert await local.read(7, "a.jpg") == b"seven"
