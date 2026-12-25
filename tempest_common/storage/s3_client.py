"""Async wrapper around the official ``minio`` SDK.

Exposes bucket lifecycle (ensure / exists / list / remove), object I/O
(put / get / stream / stat / list / remove / copy) and presigned URLs
(GET / PUT / POST). Every blocking ``Minio`` call runs in
``asyncio.to_thread`` through
:func:`~tempest_common.storage._errors.run_s3`, which translates
``minio.error.S3Error`` and ``urllib3`` transport errors into
:class:`~tempest_common.storage.StorageError` (``502``),
:class:`~tempest_common.storage.StorageUnavailableError` (``503``) or
:class:`~tempest_common.storage.StorageObjectNotFoundError` (``404``),
built via :func:`tempest_common.errors.make_error`.

The ``minio`` import is **lazy**: it loads only when
:class:`AsyncS3Client` is instantiated with ``enabled=True``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, BinaryIO

from tempest_common.errors import make_error
from tempest_common.storage._errors import run_s3
from tempest_common.storage._s3_presign import _S3PresignMixin
from tempest_common.storage._s3_stream import _S3StreamMixin
from tempest_common.storage.errors import IntegrationDisabledError

if TYPE_CHECKING:
    from minio import Minio
    from minio.datatypes import Object as _S3Object

_USER_METADATA_PREFIX: str = "x-amz-meta-"
"""Header prefix of user metadata, compared in lower case.

Header names have no case, and Go proxies such as Caddy and Traefik rewrite
them to ``X-Amz-Meta-Owner``.
"""


@dataclass(frozen=True, slots=True)
class ObjectStat:
    """Subset of object metadata returned by ``stat_object``.

    Attributes:
        bucket (str): Bucket the object lives in.
        key (str): Object key (S3 path).
        size (int): Size in bytes.
        etag (str | None): Server-side ETag (quotes stripped).
        content_type (str | None): MIME type recorded at upload.
        last_modified (datetime | None): Last modification timestamp in UTC.
        metadata (dict[str, str]): User metadata keyed without the
            ``x-amz-meta-`` prefix. S3 gives the names in lower case, however
            they were written; the local client keeps them as they were.
        raw (minio.datatypes.Object | None): Underlying ``minio`` object
            when returned by S3; ``None`` for local or fake stores.
    """

    bucket: str
    key: str
    size: int
    etag: str | None
    content_type: str | None
    last_modified: datetime | None
    metadata: dict[str, str]
    raw: _S3Object | None


@dataclass(frozen=True, slots=True)
class PutObjectItem:
    """One object to upload in an :meth:`AsyncS3Client.put_objects` batch.

    Attributes:
        key (str): Destination object key.
        data (bytes | BinaryIO): Payload. ``bytes`` is wrapped in a
            ``BytesIO``; file-like objects require ``length``.
        content_type (str): MIME type.
        metadata (dict[str, str] | None): User metadata stored under
            ``x-amz-meta-``.
        length (int | None): Payload size in bytes; ``-1`` for
            unknown-length streams.
        part_size (int): Multipart chunk size in bytes. Default 10 MiB.
    """

    key: str
    data: bytes | BinaryIO
    content_type: str = "application/octet-stream"
    metadata: dict[str, str] | None = None
    length: int | None = None
    part_size: int = 10 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ObjectDeleteError:
    """One key that ``remove_objects`` failed to delete.

    Attributes:
        key (str): Object key the store refused to delete.
        code (str): Error code reported for the key.
        message (str): Human-readable message reported by the store.
    """

    key: str
    code: str
    message: str


class AsyncS3Client(_S3StreamMixin, _S3PresignMixin):
    """Async-friendly facade over ``minio.Minio``.

    Use as an async context manager or keep a long-lived instance; the
    underlying ``Minio`` client is thread-safe and reuses its connection
    pool.
    """

    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        *,
        default_bucket: str = "uploads",
        secure: bool = False,
        region: str = "us-east-1",
        session_token: str | None = None,
        public_endpoint: str | None = None,
        public_secure: bool | None = None,
        accel_redirect: bool = False,
        accel_prefix: str = "/_bucket/",
        enabled: bool = True,
    ) -> None:
        """Initialize the client.

        Args:
            endpoint (str): ``host[:port]`` without scheme.
            access_key (str): S3 access key.
            secret_key (str): S3 secret key.
            default_bucket (str): Bucket used when no ``bucket`` keyword is
                passed.
            secure (bool): Use HTTPS when ``True``.
            region (str): S3 region.
            session_token (str | None): Optional STS session token.
            public_endpoint (str | None): Split-endpoint host used to sign
                presigned URLs.
            public_secure (bool | None): HTTPS for ``public_endpoint``.
            accel_redirect (bool): Delivery mode read by the SDK's
                ``serve_object``.
            accel_prefix (str): Internal nginx prefix for
                ``X-Accel-Redirect``. Must start with ``/``.
            enabled (bool): ``False`` skips importing ``minio`` and raises
                :class:`~tempest_common.storage.IntegrationDisabledError`
                on every operation.

        Raises:
            ValueError: When ``accel_prefix`` does not start with ``/``.
            ImportError: When ``minio`` is not installed and ``enabled`` is
                ``True``.
        """
        self.enabled: bool = enabled
        self.accel_redirect: bool = accel_redirect
        self.accel_prefix: str = self._check_accel_prefix(accel_prefix)
        self.endpoint: str = endpoint
        self.default_bucket: str = default_bucket
        self.region: str = region
        self.secure: bool = secure
        self._s3: Minio | None = None
        self._presign_s3: Minio | None = None
        self.public_endpoint: str | None = None
        self.public_secure: bool = secure
        if not enabled:
            return

        try:
            from minio import Minio
        except ImportError as exc:  # pragma: no cover - exercised via extras
            raise ImportError(
                "AsyncS3Client requires the 'minio' package. "
                'Install with: pip install "tempest-common[s3]" '
                'or pip install "tempest-fastapi-sdk[s3]"'
            ) from exc

        self._s3 = Minio(
            endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
            region=region,
            session_token=session_token,
        )

        self._presign_s3 = self._s3
        if public_endpoint:
            host, resolved_secure = self._split_public_endpoint(
                public_endpoint, default_secure=secure, override=public_secure
            )
            self.public_endpoint = host
            self.public_secure = resolved_secure
            self._presign_s3 = Minio(
                host,
                access_key=access_key,
                secret_key=secret_key,
                secure=resolved_secure,
                region=region,
                session_token=session_token,
            )

    @property
    def client(self) -> Minio:
        """Return the underlying ``minio.Minio`` for server-side calls.

        Returns:
            Minio: The configured ``minio`` client.

        Raises:
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        if self._s3 is None:
            raise make_error(
                IntegrationDisabledError,
                "The storage integration is disabled in this environment",
                details={"integration": "storage"},
            )
        return self._s3

    @property
    def _presign_client(self) -> Minio:
        """Return the client that signs presigned URLs.

        Returns:
            Minio: The signing client.

        Raises:
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        if self._presign_s3 is None:
            raise make_error(
                IntegrationDisabledError,
                "The storage integration is disabled in this environment",
                details={"integration": "storage"},
            )
        return self._presign_s3

    @staticmethod
    def _check_accel_prefix(prefix: str) -> str:
        """Validate an internal nginx prefix for ``X-Accel-Redirect``.

        Args:
            prefix (str): The configured prefix, e.g. ``"/_bucket/"``.

        Returns:
            str: The same prefix.

        Raises:
            ValueError: When ``prefix`` does not start with ``/``.
        """
        if not prefix.startswith("/"):
            raise ValueError(
                f"accel prefix must start with '/', got {prefix!r} "
                "(nginx matches X-Accel-Redirect against its own locations)"
            )
        return prefix

    @staticmethod
    def _split_public_endpoint(
        endpoint: str,
        *,
        default_secure: bool,
        override: bool | None,
    ) -> tuple[str, bool]:
        """Parse a public endpoint into ``(host[:port], secure)``.

        Args:
            endpoint (str): The configured public endpoint.
            default_secure (bool): Fallback when no scheme or override.
            override (bool | None): Explicit ``public_secure`` value.

        Returns:
            tuple[str, bool]: The bare host and the resolved secure flag.
        """
        value = endpoint.strip()
        scheme_secure: bool | None = None
        if "://" in value:
            scheme, _, value = value.partition("://")
            scheme_secure = scheme.lower() == "https"
        host = value.split("/", 1)[0].rstrip("/")
        if override is not None:
            secure = override
        elif scheme_secure is not None:
            secure = scheme_secure
        else:
            secure = default_secure
        return host, secure

    async def __aenter__(self) -> AsyncS3Client:
        """Enter the async context and return ``self``.

        Returns:
            AsyncS3Client: This instance.
        """
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Exit the async context (no-op because ``minio`` has no close)."""
        del exc_type, exc, tb
        return None

    def _bucket(self, bucket: str | None) -> str:
        """Return ``bucket`` when provided, else ``default_bucket``."""
        return bucket or self.default_bucket

    def _client_for(self, bucket: str) -> Minio:
        """Return the ``Minio`` client that talks to ``bucket``.

        Args:
            bucket (str): The resolved bucket of the operation.

        Returns:
            Minio: The client signed for ``bucket``.

        Raises:
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        del bucket
        return self.client

    def _presign_client_for(self, bucket: str) -> Minio:
        """Return the client that signs presigned URLs for ``bucket``.

        Args:
            bucket (str): The resolved bucket of the operation.

        Returns:
            Minio: :attr:`_presign_client`.

        Raises:
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        del bucket
        return self._presign_client

    async def bucket_exists(self, bucket: str | None = None) -> bool:
        """Check whether ``bucket`` exists.

        Args:
            bucket (str | None): Target bucket; defaults to
                ``default_bucket``.

        Returns:
            bool: ``True`` when the bucket exists and is reachable.
        """
        target = self._bucket(bucket)
        return await run_s3(self._client_for(target).bucket_exists, target)

    async def ensure_bucket(self, bucket: str | None = None) -> bool:
        """Create the bucket if it does not exist yet.

        Several processes may call this at once, as the workers of one
        service do at boot. When the store refuses the creation, the bucket
        is looked up once more: one that another caller created in between
        counts as already existing.

        Args:
            bucket (str | None): Target bucket; defaults to
                ``default_bucket``.

        Returns:
            bool: ``True`` when created, ``False`` when it already existed.

        Raises:
            StorageError: When the store refuses the creation and the bucket
                still does not exist, or cannot be reached
                (:class:`StorageUnavailableError`).
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        target = self._bucket(bucket)

        def _ensure() -> bool:
            from minio.error import S3Error

            client = self._client_for(target)
            if client.bucket_exists(target):
                return False
            try:
                client.make_bucket(target, location=self.region)
            except S3Error:
                if client.bucket_exists(target):
                    return False
                raise
            return True

        return await run_s3(_ensure)

    async def list_buckets(self) -> list[str]:
        """Return every bucket reachable with the current credentials.

        Returns:
            list[str]: Bucket names. Empty list when none exist.
        """

        def _list() -> list[str]:
            return [b.name for b in self.client.list_buckets()]

        return await run_s3(_list)

    async def remove_bucket(self, bucket: str | None = None) -> None:
        """Delete an empty bucket.

        Args:
            bucket (str | None): Target bucket; defaults to
                ``default_bucket``.

        Raises:
            StorageError: When the bucket is missing or non-empty, or the
                store cannot be reached (:class:`StorageUnavailableError`).
        """
        target = self._bucket(bucket)
        await run_s3(self._client_for(target).remove_bucket, target)

    async def put_object(
        self,
        key: str,
        data: bytes | BinaryIO,
        *,
        bucket: str | None = None,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
        length: int | None = None,
        part_size: int = 10 * 1024 * 1024,
    ) -> str:
        """Upload an object.

        Args:
            key (str): Destination object key.
            data (bytes | BinaryIO): Payload bytes or binary file-like.
            bucket (str | None): Override target bucket.
            content_type (str): MIME type.
            metadata (dict[str, str] | None): User metadata without prefix.
            length (int | None): Required for file-like data; pass ``-1``
                for unknown-length streams.
            part_size (int): Multipart chunk size in bytes. Default 10 MiB.

        Returns:
            str: ETag of the uploaded object (quotes stripped).

        Raises:
            ValueError: When ``data`` is file-like and ``length`` is ``None``.
            StorageError: When the upload fails (``502``) or the store is
                unreachable (:class:`StorageUnavailableError`, ``503``).
        """
        target_bucket = self._bucket(bucket)
        if isinstance(data, bytes | bytearray):
            stream: BinaryIO = BytesIO(bytes(data))
            payload_length: int = len(data) if length is None else length
        else:
            stream = data
            if length is None:
                raise ValueError(
                    "length must be provided for file-like data; pass -1 "
                    "for unknown-length streams to trigger multipart upload"
                )
            payload_length = length

        def _put() -> str:
            result = self._client_for(target_bucket).put_object(
                target_bucket,
                key,
                stream,
                payload_length,
                content_type=content_type,
                metadata=metadata,  # type: ignore[arg-type]
                part_size=part_size,
            )
            return (result.etag or "").strip('"')

        return await run_s3(_put)

    async def fput_object(
        self,
        key: str,
        file_path: str | Path,
        *,
        bucket: str | None = None,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
    ) -> str:
        """Upload a file from disk.

        Args:
            key (str): Destination object key.
            file_path (str | Path): Source path on disk.
            bucket (str | None): Override target bucket.
            content_type (str): MIME type.
            metadata (dict[str, str] | None): User metadata.

        Returns:
            str: ETag of the uploaded object (quotes stripped).

        Raises:
            FileNotFoundError: When ``file_path`` does not exist.
            StorageError: When the store refuses the request (``502``) or
                cannot be reached (:class:`StorageUnavailableError`, ``503``).
        """
        target_bucket = self._bucket(bucket)
        path = Path(file_path)

        def _fput() -> str:
            result = self._client_for(target_bucket).fput_object(
                target_bucket,
                key,
                str(path),
                content_type=content_type,
                metadata=metadata,  # type: ignore[arg-type]
            )
            return (result.etag or "").strip('"')

        return await run_s3(_fput)

    async def get_object_bytes(
        self,
        key: str,
        *,
        bucket: str | None = None,
    ) -> bytes:
        """Download an object as bytes.

        Args:
            key (str): Object key.
            bucket (str | None): Override source bucket.

        Returns:
            bytes: Object payload.

        Raises:
            StorageObjectNotFoundError: When the object is missing.
            StorageError: When the store refuses the request (``502``) or
                cannot be reached (:class:`StorageUnavailableError`, ``503``).
        """
        target = self._bucket(bucket)

        def _get() -> bytes:
            response = self._client_for(target).get_object(target, key)
            try:
                return response.read()
            finally:
                response.close()
                response.release_conn()

        return await run_s3(_get)

    async def fget_object(
        self,
        key: str,
        file_path: str | Path,
        *,
        bucket: str | None = None,
    ) -> Path:
        """Download an object straight to disk.

        Args:
            key (str): Object key.
            file_path (str | Path): Destination path; parents are created.
            bucket (str | None): Override source bucket.

        Returns:
            Path: The path the object was written to.

        Raises:
            StorageObjectNotFoundError: When the object is missing.
            StorageError: When the store refuses the request (``502``) or
                cannot be reached (:class:`StorageUnavailableError`, ``503``).
        """
        target = self._bucket(bucket)
        path = Path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        await run_s3(
            self._client_for(target).fget_object,
            target,
            key,
            str(path),
        )
        return path

    async def stat_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
    ) -> ObjectStat:
        """Fetch metadata for an object without downloading it.

        Args:
            key (str): Object key.
            bucket (str | None): Override source bucket.

        Returns:
            ObjectStat: Metadata with ``raw`` holding the ``minio`` object.

        Raises:
            StorageObjectNotFoundError: When the object is missing.
            StorageError: When the store refuses the request (``502``) or
                cannot be reached (:class:`StorageUnavailableError`, ``503``).
        """
        target = self._bucket(bucket)
        raw = await run_s3(self._client_for(target).stat_object, target, key)
        metadata: dict[str, str] = {
            name.lower().removeprefix(_USER_METADATA_PREFIX): value
            for name, value in (raw.metadata or {}).items()
            if name.lower().startswith(_USER_METADATA_PREFIX)
        }
        return ObjectStat(
            bucket=target,
            key=key,
            size=int(raw.size or 0),
            etag=(raw.etag or "").strip('"') or None,
            content_type=raw.content_type,
            last_modified=raw.last_modified,
            metadata=metadata,
            raw=raw,
        )

    async def list_objects(
        self,
        prefix: str = "",
        *,
        bucket: str | None = None,
        recursive: bool = True,
    ) -> list[str]:
        """List object keys under a prefix.

        Args:
            prefix (str): Prefix filter.
            bucket (str | None): Override source bucket.
            recursive (bool): Walk into pseudo-directories.

        Returns:
            list[str]: Object keys; ``[]`` when nothing matches.
        """
        target = self._bucket(bucket)

        def _list() -> list[str]:
            return [
                obj.object_name or ""
                for obj in self._client_for(target).list_objects(
                    target,
                    prefix=prefix,
                    recursive=recursive,
                )
            ]

        return await run_s3(_list)

    async def remove_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        version_id: str | None = None,
    ) -> None:
        """Delete an object (or a specific version).

        Args:
            key (str): Object key.
            bucket (str | None): Override target bucket.
            version_id (str | None): Optional version id to delete.

        Raises:
            StorageError: When the delete fails.
        """
        target = self._bucket(bucket)
        await run_s3(
            self._client_for(target).remove_object,
            target,
            key,
            version_id=version_id,
        )

    async def remove_objects(
        self,
        keys: Iterable[str],
        *,
        bucket: str | None = None,
    ) -> list[ObjectDeleteError]:
        """Delete many objects with S3 batch deletes.

        Duplicate keys are collapsed; missing keys count as deleted.

        Args:
            keys (Iterable[str]): Object keys to delete.
            bucket (str | None): Override target bucket.

        Returns:
            list[ObjectDeleteError]: Keys the store refused to delete;
            ``[]`` when every key succeeded.

        Raises:
            StorageError: When a whole batch request fails.
        """
        from minio.deleteobjects import DeleteObject

        target = self._bucket(bucket)
        unique = list(dict.fromkeys(keys))
        if not unique:
            return []

        def _remove() -> list[ObjectDeleteError]:
            return [
                ObjectDeleteError(
                    key=error.name or "",
                    code=error.code or "",
                    message=error.message or "",
                )
                for error in self._client_for(target).remove_objects(
                    target,
                    [DeleteObject(key) for key in unique],
                )
            ]

        return await run_s3(_remove)

    async def copy_object(
        self,
        source_key: str,
        dest_key: str,
        *,
        source_bucket: str | None = None,
        dest_bucket: str | None = None,
    ) -> str:
        """Copy an object inside the same store.

        Args:
            source_key (str): Source object key.
            dest_key (str): Destination object key.
            source_bucket (str | None): Source bucket; defaults to
                ``default_bucket``.
            dest_bucket (str | None): Destination bucket; defaults to
                ``default_bucket``.

        Returns:
            str: ETag of the copied object (quotes stripped).

        Raises:
            StorageObjectNotFoundError: When the source is missing.
            StorageError: When the store refuses the request (``502``) or
                cannot be reached (:class:`StorageUnavailableError`, ``503``).
        """
        from minio.commonconfig import CopySource

        src_bucket = source_bucket or self.default_bucket
        dst_bucket = dest_bucket or self.default_bucket

        def _copy() -> str:
            result = self._client_for(dst_bucket).copy_object(
                dst_bucket,
                dest_key,
                CopySource(src_bucket, source_key),
            )
            return (result.etag or "").strip('"')

        return await run_s3(_copy)


__all__: list[str] = [
    "AsyncS3Client",
    "ObjectDeleteError",
    "ObjectStat",
    "PutObjectItem",
]
