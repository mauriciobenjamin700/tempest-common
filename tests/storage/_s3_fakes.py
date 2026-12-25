"""In-memory fake of ``minio.Minio`` for storage unit tests."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import patch

from minio.error import S3Error

from tempest_common.storage import AsyncS3Client, LocalObjectStorageClient


def refusal(code: str, resource: str) -> S3Error:
    """Build the error ``minio`` raises when the store refuses a request.

    Args:
        code (str): The S3 error code, such as ``NoSuchBucket``.
        resource (str): The path the request named.

    Returns:
        S3Error: The error, without an HTTP response behind it.
    """
    return S3Error(
        response=None,  # type: ignore[arg-type]
        code=code,
        message=f"{code} from the fake",
        resource=resource,
        request_id="",
        host_id="",
    )


class _FakeObject:
    """Stand-in for ``minio.datatypes.Object``."""

    def __init__(
        self,
        *,
        bucket: str,
        key: str,
        size: int,
        data: bytes,
        content_type: str,
        metadata: dict[str, str],
    ) -> None:
        self.bucket_name: str = bucket
        self.object_name: str = key
        self.size: int = size
        self.etag: str = f'"etag-{key}"'
        self.content_type: str = content_type
        self.last_modified: datetime = datetime(2026, 1, 1)
        self.metadata: dict[str, str] = {
            f"x-amz-meta-{k}": v for k, v in metadata.items()
        }
        self._data: bytes = data


class _FakeResponse:
    """Minimal urllib3-like response surface used by ``Minio.get_object``."""

    def __init__(self, payload: bytes) -> None:
        self._buffer: BytesIO = BytesIO(payload)
        self.closed: bool = False
        self.released: bool = False

    def read(self, amt: int | None = None) -> bytes:
        return self._buffer.read() if amt is None else self._buffer.read(amt)

    def close(self) -> None:
        self.closed = True

    def release_conn(self) -> None:
        self.released = True


class _FakeMinio:
    """In-memory fake covering the methods ``AsyncS3Client`` calls.

    Creating a bucket twice and listing one that does not exist are refused
    with the codes a real server answers. Writing is more lenient than a
    real server: the first object creates its bucket.
    """

    def __init__(self, *_: Any, **__: Any) -> None:
        self.buckets: dict[str, dict[str, _FakeObject]] = {}
        self.get_calls: list[tuple[str, int, int]] = []
        self.presign_overrides: list[dict[str, str]] = []
        self.batch_deletes: list[list[str]] = []
        self.refuse: set[str] = set()

    def bucket_exists(self, bucket: str) -> bool:
        return bucket in self.buckets

    def make_bucket(self, bucket: str, location: str | None = None) -> None:
        del location
        created: dict[str, _FakeObject] = {}
        if self.buckets.setdefault(bucket, created) is not created:
            raise refusal("BucketAlreadyOwnedByYou", f"/{bucket}")

    def list_buckets(self) -> list[Any]:
        return [type("B", (), {"name": name})() for name in self.buckets]

    def remove_bucket(self, bucket: str) -> None:
        del self.buckets[bucket]

    def put_object(
        self,
        bucket: str,
        key: str,
        data: Any,
        length: int,
        *,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
        part_size: int = 10 * 1024 * 1024,
    ) -> Any:
        del length, part_size
        payload = data.read()
        self.buckets.setdefault(bucket, {})[key] = _FakeObject(
            bucket=bucket,
            key=key,
            size=len(payload),
            data=payload,
            content_type=content_type,
            metadata=metadata or {},
        )
        return type("R", (), {"etag": f'"etag-{key}"'})()

    def fput_object(
        self,
        bucket: str,
        key: str,
        file_path: str,
        *,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
    ) -> Any:
        payload = Path(file_path).read_bytes()
        self.buckets.setdefault(bucket, {})[key] = _FakeObject(
            bucket=bucket,
            key=key,
            size=len(payload),
            data=payload,
            content_type=content_type,
            metadata=metadata or {},
        )
        return type("R", (), {"etag": f'"etag-{key}"'})()

    def _find(self, bucket: str, key: str) -> _FakeObject:
        """Return an object, or raise what ``minio`` raises for a missing one."""
        found = self.buckets.get(bucket, {}).get(key)
        if found is None:
            raise refusal("NoSuchKey", f"/{bucket}/{key}")
        return found

    def get_object(
        self, bucket: str, key: str, offset: int = 0, length: int = 0
    ) -> _FakeResponse:
        self.get_calls.append((key, offset, length))
        data = self._find(bucket, key)._data
        end = offset + length if length else len(data)
        return _FakeResponse(data[offset:end])

    def fget_object(self, bucket: str, key: str, file_path: str) -> None:
        Path(file_path).write_bytes(self.buckets[bucket][key]._data)

    def stat_object(self, bucket: str, key: str) -> _FakeObject:
        return self._find(bucket, key)

    def list_objects(
        self,
        bucket: str,
        prefix: str = "",
        recursive: bool = True,
    ) -> list[_FakeObject]:
        del recursive
        if bucket not in self.buckets:
            raise refusal("NoSuchBucket", f"/{bucket}")
        return [
            obj for key, obj in self.buckets[bucket].items() if key.startswith(prefix)
        ]

    def remove_object(
        self,
        bucket: str,
        key: str,
        version_id: str | None = None,
    ) -> None:
        del version_id
        self.buckets.get(bucket, {}).pop(key, None)

    def remove_objects(self, bucket: str, delete_object_list: Any) -> Any:
        self.batch_deletes.append([obj.name for obj in delete_object_list])
        for obj in self.batch_deletes[-1]:
            if obj in self.refuse:
                continue
            self.buckets.get(bucket, {}).pop(obj, None)
        return iter(
            type("E", (), {"name": key, "code": "AccessDenied", "message": "no"})()
            for key in self.batch_deletes[-1]
            if key in self.refuse
        )

    def copy_object(
        self,
        dst_bucket: str,
        dst_key: str,
        source: Any,
    ) -> Any:
        src = self.buckets[source.bucket_name][source.object_name]
        self.buckets.setdefault(dst_bucket, {})[dst_key] = _FakeObject(
            bucket=dst_bucket,
            key=dst_key,
            size=src.size,
            data=src._data,
            content_type=src.content_type,
            metadata={
                k.removeprefix("x-amz-meta-"): v for k, v in src.metadata.items()
            },
        )
        return type("R", (), {"etag": f'"etag-{dst_key}"'})()

    def presigned_get_object(
        self,
        bucket: str,
        key: str,
        expires: timedelta,
        response_headers: dict[str, str] | None = None,
    ) -> str:
        self.presign_overrides.append(dict(response_headers or {}))
        return (
            f"https://fake.minio/{bucket}/{key}"
            f"?op=GET&exp={int(expires.total_seconds())}"
        )

    def presigned_put_object(
        self,
        bucket: str,
        key: str,
        expires: timedelta,
    ) -> str:
        return (
            f"https://fake.minio/{bucket}/{key}"
            f"?op=PUT&exp={int(expires.total_seconds())}"
        )


def fake_s3_client(bucket: str = "uploads") -> tuple[AsyncS3Client, _FakeMinio]:
    """Build a client whose ``minio`` is the in-memory fake.

    Args:
        bucket (str): The client's default bucket.

    Returns:
        tuple[AsyncS3Client, _FakeMinio]: The client and its fake.
    """
    fake = _FakeMinio()
    with patch("minio.Minio", lambda *_, **__: fake):
        client = AsyncS3Client(
            endpoint="h:9000", access_key="a", secret_key="s", default_bucket=bucket
        )
    return client, fake


def local_client(
    base_dir: Path,
    bucket: str = "uploads",
    encryption_keys: Mapping[str, bytes] | None = None,
) -> LocalObjectStorageClient:
    """Build a local client over a directory.

    Args:
        base_dir (Path): The store's root.
        bucket (str): The client's default bucket.
        encryption_keys (Mapping[str, bytes] | None): Encryption at rest.

    Returns:
        LocalObjectStorageClient: The client.
    """
    return LocalObjectStorageClient(
        base_dir,
        public_url="https://api.example.com",
        signing_secret="s" * 32,
        default_bucket=bucket,
        encryption_keys=encryption_keys,
    )
