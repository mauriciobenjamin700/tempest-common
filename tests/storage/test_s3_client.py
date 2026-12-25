"""Tests for ``AsyncS3Client`` and ``LocalObjectStorageClient``."""

from __future__ import annotations

from datetime import timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from tempest_common.security import verify_path
from tempest_common.storage import (
    LOCAL_STORAGE_GET_PURPOSE,
    AsyncS3Client,
    LocalObjectNotFoundError,
    LocalObjectStorageClient,
    PutObjectItem,
    bound_purpose,
)
from tests.storage._s3_fakes import _FakeMinio


@pytest.fixture
def fake_minio(monkeypatch: pytest.MonkeyPatch) -> _FakeMinio:
    fake = _FakeMinio()
    monkeypatch.setattr("minio.Minio", lambda *args, **kwargs: fake)
    return fake


async def test_s3_client_lifecycle_and_io(
    fake_minio: _FakeMinio, tmp_path: Path
) -> None:
    del fake_minio
    async with AsyncS3Client("localhost:9000", "ak", "sk", default_bucket="b") as s3:
        assert await s3.ensure_bucket() is True
        assert await s3.ensure_bucket() is False
        assert await s3.bucket_exists() is True
        assert await s3.list_buckets() == ["b"]
        assert await s3.put_object("a.txt", b"hello", metadata={"owner": "1"}) == (
            "etag-a.txt"
        )
        assert (
            await s3.put_object("s.txt", BytesIO(b"stream"), length=6) == "etag-s.txt"
        )
        assert await s3.get_object_bytes("a.txt") == b"hello"
        stat = await s3.stat_object("a.txt")
        assert stat.size == 5
        assert stat.metadata == {"owner": "1"}
        out = await s3.fget_object("a.txt", tmp_path / "dl.txt")
        assert out.read_bytes() == b"hello"
        assert await s3.list_objects() == ["a.txt", "s.txt"]
        chunks = [c async for c in await s3.stream_object("a.txt", offset=1, length=3)]
        assert b"".join(chunks) == b"ell"
        assert await s3.copy_object("a.txt", "c.txt") == "etag-c.txt"
        batch = await s3.put_objects([PutObjectItem(key="d.txt", data=b"d")])
        assert batch == {"d.txt": "etag-d.txt"}
        assert await s3.get_objects_bytes(["a.txt", "d.txt"]) == {
            "a.txt": b"hello",
            "d.txt": b"d",
        }
        urls = await s3.presigned_get_urls(["a.txt"], expires=timedelta(minutes=5))
        assert "op=GET" in urls["a.txt"]
        assert "op=PUT" in await s3.presigned_put_url("a.txt")
        await s3.remove_object("c.txt")
        assert await s3.remove_objects(["a.txt", "d.txt"]) == []
        await s3.remove_bucket()


async def test_s3_metadata_names_ignore_the_case_of_the_header(
    fake_minio: _FakeMinio,
) -> None:
    """Go proxies such as Caddy and Traefik send ``X-Amz-Meta-Owner``."""
    s3 = AsyncS3Client("localhost:9000", "ak", "sk", default_bucket="b")
    await s3.put_object("a", b"x", metadata={"owner": "7"})
    fake_minio.buckets["b"]["a"].metadata = {
        "Content-Type": "text/plain",
        "X-Amz-Meta-Owner": "7",
    }
    assert (await s3.stat_object("a")).metadata == {"owner": "7"}


async def test_s3_public_endpoint_split() -> None:
    s3 = AsyncS3Client(
        "minio.internal:9000",
        "ak",
        "sk",
        public_endpoint="https://cdn.example.com/prefix",
    )
    assert s3.public_endpoint == "cdn.example.com"
    assert s3.public_secure is True
    url = await s3.presigned_get_url("x/y.png")
    assert url.startswith("https://cdn.example.com/uploads/x/y.png")


async def test_local_client_round_trip_and_signed_links(tmp_path: Path) -> None:
    client = LocalObjectStorageClient(
        tmp_path,
        public_url="https://api.example.com",
        signing_secret="secret-value",
        default_bucket="media",
    )
    etag = await client.put_object(
        "dir/a.txt", b"hello", content_type="text/plain", metadata={"k": "v"}
    )
    stat = await client.stat_object("dir/a.txt")
    assert stat.etag == etag
    assert stat.size == 5
    assert stat.content_type == "text/plain"
    assert stat.metadata == {"k": "v"}
    assert stat.raw is None
    assert await client.list_objects() == ["dir/a.txt"]
    assert await client.list_objects(recursive=False) == ["dir/"]
    chunks = [
        c async for c in await client.stream_object("dir/a.txt", offset=1, length=3)
    ]
    assert b"".join(chunks) == b"ell"

    url = await client.presigned_get_url(
        "dir/a.txt", filename="doc.txt", media_type="text/plain", as_attachment=False
    )
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    verify_path(
        parts.path,
        expires=int(query["expires"][0]),
        signature=query["signature"][0],
        secret="secret-value",
        purpose=bound_purpose(
            LOCAL_STORAGE_GET_PURPOSE,
            {
                "filename": "doc.txt",
                "media_type": "text/plain",
                "disposition": "inline",
            },
        ),
    )

    post = await client.presigned_post_policy(
        "dir/b.txt", max_bytes=1024, content_type="text/plain"
    )
    assert post.max_bytes == 1024
    assert post.fields == {"key": "dir/b.txt", "Content-Type": "text/plain"}

    await client.remove_object("dir/a.txt")
    with pytest.raises(LocalObjectNotFoundError):
        await client.stat_object("dir/a.txt")
    with pytest.raises(ValueError, match="invalid object key"):
        client.object_path("../escape")
