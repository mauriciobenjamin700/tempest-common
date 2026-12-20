"""The framework-free :class:`DownloadableStore` protocol.

The Starlette helper ``object_download_response`` stays in
``tempest-fastapi-sdk``; this module carries only the store protocol so
clients and downstream packages can share it without importing Starlette.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from tempest_common.storage.s3_client import ObjectStat


class DownloadableStore(Protocol):
    """The two reads ``object_download_response`` makes on a store.

    Signatures match :class:`~tempest_common.storage.AsyncS3Client` and
    :class:`~tempest_common.storage.LocalObjectStorageClient` exactly,
    keeping ``key`` positional-or-keyword so the SDK's
    ``test_storage_client_signature_guard`` continues to pass.
    """

    async def stat_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
    ) -> ObjectStat:
        """Fetch an object's metadata.

        Args:
            key (str): Object key.
            bucket (str | None): Override source bucket.

        Returns:
            ObjectStat: Size, content type, ETag and metadata.
        """
        ...

    async def stream_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        chunk_size: int = 64 * 1024,
        offset: int = 0,
        length: int | None = None,
    ) -> AsyncIterator[bytes]:
        """Open an object, or one byte range of it, as a chunk stream.

        Args:
            key (str): Object key.
            bucket (str | None): Override source bucket.
            chunk_size (int): Bytes per chunk.
            offset (int): First byte to read.
            length (int | None): Bytes to read from ``offset``; ``None``
                reads to the end.

        Returns:
            AsyncIterator[bytes]: The chunks, in order.
        """
        ...


__all__: list[str] = ["DownloadableStore"]
