"""Framework-free object streaming mixin for :class:`AsyncS3Client`.

``stream_object`` reads in chunks and ``write_stream`` writes from chunks.

Split out of the SDK's ``_s3_serve.py`` so :class:`AsyncS3Client` in
``tempest-common`` keeps ``stream_object`` (required by
:class:`~tempest_common.storage.DownloadableStore` and
:class:`~tempest_common.storage.tus.TusObjectClient`) without importing
Starlette. The HTTP response methods (``download_response``,
``accel_redirect_response`` and ``serve_object``) stay in
``tempest-fastapi-sdk``.
"""

from __future__ import annotations

import asyncio
import tempfile
from collections.abc import AsyncIterator
from typing import BinaryIO, cast

from tempest_common.errors import PayloadTooLargeError, make_error
from tempest_common.storage._errors import run_s3
from tempest_common.storage._s3_surface import _S3ClientSurface

_SPOOL_MEMORY_BYTES: int = 1024 * 1024
"""Bytes of a streamed upload kept in memory before it goes to disk."""


class _S3StreamMixin(_S3ClientSurface):
    """Stream objects to and from S3 in chunks."""

    async def stream_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        chunk_size: int = 64 * 1024,
        offset: int = 0,
        length: int | None = None,
    ) -> AsyncIterator[bytes]:
        """Stream an object (or one byte range of it) in fixed-size chunks.

        Each ``chunk_size`` read runs in a worker thread via
        :func:`~tempest_common.storage._errors.run_s3` so the event loop
        yields between chunks.

        Args:
            key (str): Object key.
            bucket (str | None): Override source bucket.
            chunk_size (int): Bytes per chunk. Default 64 KiB.
            offset (int): First byte to read. Default ``0``.
            length (int | None): How many bytes to read from ``offset``.
                ``None`` (default) reads to the end of the object.

        Returns:
            AsyncIterator[bytes]: Async generator yielding chunks until the
            stream ends.

        Raises:
            ValueError: When ``offset`` is negative, or ``length`` or
                ``chunk_size`` is not positive.
            StorageObjectNotFoundError: When the object is missing.
            StorageError: When the store refuses the request (``502``) or
                cannot be reached (:class:`StorageUnavailableError`, ``503``).
        """
        if offset < 0:
            raise ValueError("offset must be zero or positive")
        if length is not None and length < 1:
            raise ValueError("length must be at least 1; pass None to read to the end")
        if chunk_size < 1:
            raise ValueError("chunk_size must be at least 1")
        target = self._bucket(bucket)
        if offset == 0 and length is None:
            response = await run_s3(self._client_for(target).get_object, target, key)
        else:
            response = await run_s3(
                self._client_for(target).get_object,
                target,
                key,
                offset=offset,
                length=length or 0,
            )

        async def _iter() -> AsyncIterator[bytes]:
            try:
                while True:
                    chunk = await run_s3(response.read, chunk_size)
                    if not chunk:
                        return
                    yield chunk
            finally:
                await run_s3(response.close)
                await run_s3(response.release_conn)

        return _iter()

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
        """Upload an object from an async chunk stream, capped at ``max_bytes``.

        S3 needs the size before the first byte, so the stream is spooled
        first: up to 1 MiB in memory, the rest in a temporary file that
        never outlives the call. The upload starts only after the last
        chunk, so a stream that raises or grows past ``max_bytes`` sends
        nothing, and an object already under ``key`` is untouched.

        Args:
            key (str): Destination object key.
            chunks (AsyncIterator[bytes]): Payload chunks in order.
            bucket (str | None): Override target bucket.
            content_type (str): MIME type.
            metadata (dict[str, str] | None): User metadata.
            max_bytes (int | None): Largest payload accepted.

        Returns:
            str: ETag of the uploaded object (quotes stripped).

        Raises:
            PayloadTooLargeError: When the stream exceeds ``max_bytes``
                (``413`` ``FILE_TOO_LARGE``).
            StorageError: When the store refuses the upload (``502``) or
                cannot be reached (:class:`StorageUnavailableError`, ``503``).
            OSError: When the temporary file cannot be written.
            IntegrationDisabledError: When built with ``enabled=False``;
                the stream is not read.
        """
        self._client_for(self._bucket(bucket))
        total = 0
        with tempfile.SpooledTemporaryFile(max_size=_SPOOL_MEMORY_BYTES) as spool:
            async for chunk in chunks:
                total += len(chunk)
                if max_bytes is not None and total > max_bytes:
                    raise make_error(
                        PayloadTooLargeError,
                        details={"max_size_bytes": max_bytes},
                    )
                await asyncio.to_thread(spool.write, chunk)
            spool.seek(0)
            return await self.put_object(
                key,
                cast("BinaryIO", spool),
                bucket=bucket,
                content_type=content_type,
                metadata=metadata,
                length=total,
            )


__all__: list[str] = ["_S3StreamMixin"]
