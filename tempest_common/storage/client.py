"""One protocol for the S3 and the local object-storage clients.

:class:`ObjectStorageClient` is the surface
:class:`~tempest_common.storage.AsyncS3Client`,
:class:`~tempest_common.storage.BucketRoutedS3Client` and
:class:`~tempest_common.storage.LocalObjectStorageClient` share, so code that
runs over a directory in development and over S3 in production names one type
and never asks ``isinstance``. :class:`ReadableObjectStore` is its read half:
what :func:`~tempest_common.storage.copy_storage` needs from a source it must
not write to.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable
from datetime import timedelta
from typing import TYPE_CHECKING, BinaryIO, Protocol

from tempest_common.storage._download import DownloadableStore

if TYPE_CHECKING:
    from tempest_common.storage.presign import PresignedPost
    from tempest_common.storage.s3_client import ObjectDeleteError


class ReadableObjectStore(DownloadableStore, Protocol):
    """A store that can be listed and read, and offers nothing that writes.

    :class:`~tempest_common.storage.DownloadableStore` plus the listing.
    """

    async def list_objects(
        self,
        prefix: str = "",
        *,
        bucket: str | None = None,
        recursive: bool = True,
    ) -> list[str]:
        """List object keys under ``prefix``.

        Args:
            prefix (str): Prefix filter.
            bucket (str | None): Override source bucket.
            recursive (bool): Descend into "subdirectories".

        Returns:
            list[str]: The matching keys; ``[]`` when nothing matches.
        """
        ...


class ObjectStorageClient(ReadableObjectStore, Protocol):
    """Everything the S3 and the local client both do.

    The signatures are the ones of
    :class:`~tempest_common.storage.LocalObjectStorageClient`;
    :class:`~tempest_common.storage.AsyncS3Client` accepts the same calls and
    adds keyword arguments of its own (``part_size``).

    A missing object raises a :class:`FileNotFoundError` from both:
    :class:`~tempest_common.storage.StorageObjectNotFoundError` on S3,
    :class:`~tempest_common.storage.LocalObjectNotFoundError` on disk.
    """

    async def bucket_exists(self, bucket: str | None = None) -> bool:
        """Tell whether a bucket exists.

        Args:
            bucket (str | None): The bucket; ``None`` for the default.

        Returns:
            bool: ``True`` when it does.
        """
        ...

    async def ensure_bucket(self, bucket: str | None = None) -> bool:
        """Create a bucket when it does not exist yet.

        Safe to call from several processes at once: one of them creates
        the bucket and answers ``True``, the others answer ``False``.

        Args:
            bucket (str | None): The bucket; ``None`` for the default.

        Returns:
            bool: ``True`` when created, ``False`` when it already existed.
        """
        ...

    async def put_object(
        self,
        key: str,
        data: bytes | BinaryIO,
        *,
        bucket: str | None = None,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
        length: int | None = None,
    ) -> str:
        """Store one object, replacing any previous one.

        Args:
            key (str): Object key.
            data (bytes | BinaryIO): The payload.
            bucket (str | None): Override target bucket.
            content_type (str): MIME type stored with the object.
            metadata (dict[str, str] | None): User metadata.
            length (int | None): Payload size, required by S3 when ``data``
                is a stream.

        Returns:
            str: The object's ETag.
        """
        ...

    async def write_stream(
        self,
        key: str,
        chunks: AsyncIterator[bytes],
        *,
        bucket: str | None = None,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
        max_bytes: int | None = None,
    ) -> str:
        """Store one object from an async chunk stream.

        The object only appears under ``key`` once the whole stream was
        read: a stream that raises, or that exceeds ``max_bytes``, leaves the
        store as it was.

        Args:
            key (str): Object key.
            chunks (AsyncIterator[bytes]): Payload chunks, in order.
            bucket (str | None): Override target bucket.
            content_type (str): MIME type stored with the object.
            metadata (dict[str, str] | None): User metadata.
            max_bytes (int | None): Largest payload accepted.

        Returns:
            str: The object's ETag.
        """
        ...

    async def remove_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        version_id: str | None = None,
    ) -> None:
        """Delete one object; a missing key is not an error.

        Args:
            key (str): Object key.
            bucket (str | None): Override target bucket.
            version_id (str | None): Version to delete, on a versioned S3
                bucket.
        """
        ...

    async def remove_objects(
        self,
        keys: Iterable[str],
        *,
        bucket: str | None = None,
    ) -> list[ObjectDeleteError]:
        """Delete many objects in batch.

        Args:
            keys (Iterable[str]): Object keys.
            bucket (str | None): Override target bucket.

        Returns:
            list[ObjectDeleteError]: The keys the store refused to delete.
        """
        ...

    async def presigned_get_url(
        self,
        key: str,
        *,
        bucket: str | None = None,
        expires: timedelta = timedelta(hours=1),
        filename: str | None = None,
        media_type: str | None = None,
        as_attachment: bool | None = None,
    ) -> str:
        """Generate a temporary download URL.

        Args:
            key (str): Object key.
            bucket (str | None): Override source bucket.
            expires (timedelta): URL lifetime; at most 7 days.
            filename (str | None): Name presented to the client, signed in.
            media_type (str | None): ``Content-Type`` the link answers with,
                signed in.
            as_attachment (bool | None): Download or ``inline``, signed in.

        Returns:
            str: The presigned URL.
        """
        ...

    async def presigned_put_url(
        self,
        key: str,
        *,
        bucket: str | None = None,
        expires: timedelta = timedelta(minutes=15),
    ) -> str:
        """Generate a temporary upload URL.

        Args:
            key (str): Destination object key.
            bucket (str | None): Override target bucket.
            expires (timedelta): URL lifetime; at most 7 days.

        Returns:
            str: The presigned URL accepting a ``PUT``.
        """
        ...

    async def presigned_post_policy(
        self,
        key: str,
        *,
        max_bytes: int,
        content_type: str | None = None,
        min_bytes: int = 0,
        bucket: str | None = None,
        expires: timedelta = timedelta(minutes=15),
    ) -> PresignedPost:
        """Generate a form upload the store caps at ``max_bytes``.

        Args:
            key (str): Destination object key.
            max_bytes (int): Largest accepted file.
            content_type (str | None): The only ``Content-Type`` accepted.
            min_bytes (int): Smallest accepted file.
            bucket (str | None): Override target bucket.
            expires (timedelta): Lifetime; at most 7 days.

        Returns:
            PresignedPost: URL, form fields and cap.
        """
        ...


__all__: list[str] = ["ObjectStorageClient", "ReadableObjectStore"]
