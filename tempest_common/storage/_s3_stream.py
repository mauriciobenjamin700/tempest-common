"""Framework-free object streaming mixin for :class:`AsyncS3Client`.

Split out of the SDK's ``_s3_serve.py`` so :class:`AsyncS3Client` in
``tempest-common`` keeps ``stream_object`` (required by
:class:`~tempest_common.storage.DownloadableStore` and
:class:`~tempest_common.storage.tus.TusObjectClient`) without importing
Starlette. The HTTP response methods (``download_response``,
``accel_redirect_response`` and ``serve_object``) stay in
``tempest-fastapi-sdk``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from tempest_common.storage._errors import run_s3
from tempest_common.storage._s3_surface import _S3ClientSurface


class _S3StreamMixin(_S3ClientSurface):
    """Stream an object (or byte range) from S3 in fixed-size chunks."""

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


__all__: list[str] = ["_S3StreamMixin"]
