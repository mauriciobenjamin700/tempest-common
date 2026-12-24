"""An :class:`~tempest_common.storage.UploadStorage` over an object client.

``LocalUploadStorage`` writes to a bare directory: no bucket, no metadata, no
link. :class:`ObjectUploadStorage` writes through an
:class:`~tempest_common.storage.ObjectStorageClient` instead, so an upload
lands in the store the rest of the service already uses, on disk or on S3.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from datetime import timedelta

from tempest_common.errors import make_error
from tempest_common.media.errors import InvalidFileTypeError
from tempest_common.storage.client import ObjectStorageClient
from tempest_common.storage.upload_storage import ContentValidator, UploadResult


class ObjectUploadStorage:
    """:class:`~tempest_common.storage.UploadStorage` on an object client.

    Streams the payload through the client's ``write_stream``, so a large
    upload never sits whole in memory, and a refused one leaves the store as
    it was, including an object already under that key.

    Example:
        >>> storage = ObjectUploadStorage(client, bucket="models")
        >>> storage = ObjectUploadStorage(lambda: app.state.storage)
    """

    def __init__(
        self,
        client: ObjectStorageClient | Callable[[], ObjectStorageClient],
        *,
        bucket: str | None = None,
    ) -> None:
        """Keep the client, or the way to get it.

        Args:
            client (ObjectStorageClient | Callable[[], ObjectStorageClient]):
                The client, or a function that returns it. The function is
                called on every operation, for a storage built before the
                client exists (a router mounted before the lifespan runs).
            bucket (str | None): Target bucket. ``None`` uses the client's
                default.
        """
        self._source: ObjectStorageClient | Callable[[], ObjectStorageClient] = client
        self.bucket: str | None = bucket

    @property
    def client(self) -> ObjectStorageClient:
        """The object-storage client the next operation uses.

        Returns:
            ObjectStorageClient: The client given, or what the function
            returned.
        """
        if callable(self._source):
            return self._source()
        return self._source

    async def write_stream(
        self,
        key: str,
        chunks: AsyncIterator[bytes],
        *,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
        max_size_bytes: int | None = None,
        validator: ContentValidator | None = None,
    ) -> UploadResult:
        """Store ``chunks`` under ``key``.

        Args:
            key (str): Object key.
            chunks (AsyncIterator[bytes]): Source stream.
            content_type (str): MIME type stored with the object.
            metadata (dict[str, str] | None): User metadata.
            max_size_bytes (int | None): Largest payload accepted.
            validator (ContentValidator | None): Called with the first
                chunk.

        Returns:
            UploadResult: Key, size and a signed download URL. ``path`` is
            ``None`` even on disk, where the file may be encrypted: read the
            object back through the client.

        Raises:
            InvalidFileTypeError: When ``validator`` refuses the first
                chunk.
            PayloadTooLargeError: When the stream exceeds
                ``max_size_bytes``.
            ValueError: When the client refuses the key or the bucket name.
        """
        client = self.client
        size = 0

        async def _checked() -> AsyncIterator[bytes]:
            nonlocal size
            first = True
            async for chunk in chunks:
                if first:
                    first = False
                    if validator is not None and not validator(chunk):
                        raise make_error(
                            InvalidFileTypeError,
                            details={"reason": "validator rejected first chunk"},
                        )
                size += len(chunk)
                yield chunk

        await client.write_stream(
            key,
            _checked(),
            bucket=self.bucket,
            content_type=content_type,
            metadata=metadata,
            max_bytes=max_size_bytes,
        )
        url = await client.presigned_get_url(key, bucket=self.bucket)
        return UploadResult(key=key, size=size, path=None, url=url)

    async def delete(self, key: str) -> bool:
        """Delete the object under ``key``.

        Args:
            key (str): Object key.

        Returns:
            bool: ``True`` when an object was removed, ``False`` when there
            was none.
        """
        if not await self.exists(key):
            return False
        await self.client.remove_object(key, bucket=self.bucket)
        return True

    async def exists(self, key: str) -> bool:
        """Tell whether an object lives at ``key``.

        Args:
            key (str): Object key.

        Returns:
            bool: ``False`` only for a missing object. An unreachable store,
            a refused credential or an invalid key raises.
        """
        try:
            await self.client.stat_object(key, bucket=self.bucket)
        except FileNotFoundError:
            return False
        return True

    async def presigned_url(
        self,
        key: str,
        *,
        expires: timedelta = timedelta(hours=1),
    ) -> str | None:
        """Return a signed download URL.

        Args:
            key (str): Object key.
            expires (timedelta): URL lifetime.

        Returns:
            str | None: The signed URL, never ``None``.
        """
        return await self.client.presigned_get_url(
            key, bucket=self.bucket, expires=expires
        )


__all__: list[str] = ["ObjectUploadStorage"]
