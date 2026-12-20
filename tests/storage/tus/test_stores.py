"""Round-trip tests for :class:`LocalTusStore` and :class:`S3TusStore`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

import pytest

from tempest_common.storage import LocalObjectStorageClient
from tempest_common.storage.tus import LocalTusStore, S3TusStore, TusUpload

DIGEST: str = "a" * 64


async def test_local_tus_store_full_lifecycle(tmp_path: Path) -> None:
    store = LocalTusStore(tmp_path)
    upload_id = "u" * 32
    upload = TusUpload(
        id=upload_id,
        length=10,
        offset=0,
        metadata={"filename": "file.bin"},
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        idempotency_digest=DIGEST,
    )
    await store.create(upload)
    await store.remember_idempotent(DIGEST, upload_id)
    assert await store.find_idempotent(DIGEST) == upload_id
    assert await store.list_ids() == [upload_id]

    await store.write(upload, BytesIO(b"hello"), 5)
    upload.offset = 5
    await store.save(upload)
    await store.write(upload, BytesIO(b"world"), 5)
    upload.offset = 10
    await store.save(upload)
    await store.finalize(upload)

    reloaded = await store.load(upload_id)
    assert reloaded is not None and reloaded.completed
    data = b"".join([chunk async for chunk in store.stream(upload_id, chunk_size=3)])
    assert data == b"helloworld"

    assert await store.purge_expired() == []
    await store.delete(upload_id)
    assert await store.load(upload_id) is None
    assert await store.find_idempotent(DIGEST) is None


async def test_s3_tus_store_full_lifecycle_over_local_client(tmp_path: Path) -> None:
    client = LocalObjectStorageClient(
        tmp_path, public_url="https://api.example.com", signing_secret="s"
    )
    store = S3TusStore(client, prefix="tus")
    upload_id = "s" * 32
    upload = TusUpload(id=upload_id, length=10, idempotency_digest=DIGEST)
    await store.create(upload)
    await store.remember_idempotent(DIGEST, upload_id)
    assert await store.find_idempotent(DIGEST) == upload_id

    await store.write(upload, BytesIO(b"hello"), 5)
    upload.offset = 5
    await store.save(upload)
    await store.write(upload, BytesIO(b"world"), 5)
    upload.offset = 10
    await store.finalize(upload)
    await store.save(upload)
    await store.discard_parts(upload)

    assert await store.list_ids() == [upload_id]
    data = b"".join([chunk async for chunk in store.stream(upload_id, chunk_size=4)])
    assert data == b"helloworld"

    await store.delete(upload_id)
    assert await store.load(upload_id) is None
    assert await store.find_idempotent(DIGEST) is None


async def test_s3_tus_store_finalize_refuses_missing_bytes(tmp_path: Path) -> None:
    client = LocalObjectStorageClient(
        tmp_path, public_url="https://api.example.com", signing_secret="s"
    )
    store = S3TusStore(client)
    upload = TusUpload(id="m" * 32, length=10)
    await store.create(upload)
    await store.write(upload, BytesIO(b"abc"), 3)
    with pytest.raises(RuntimeError, match="missing bytes at 3"):
        await store.finalize(upload)


async def test_purge_expired_removes_only_incomplete_expired(tmp_path: Path) -> None:
    store = LocalTusStore(tmp_path)
    past = datetime.now(UTC) - timedelta(minutes=5)
    expired = TusUpload(id="e" * 32, length=10, offset=2, expires_at=past)
    complete = TusUpload(id="c" * 32, length=10, offset=10, expires_at=past)
    await store.create(expired)
    await store.create(complete)
    assert await store.purge_expired() == ["e" * 32]
    assert await store.list_ids() == ["c" * 32]
