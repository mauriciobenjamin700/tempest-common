"""Framework-free read-side methods of :class:`LocalObjectStorageClient`.

Split from the SDK's ``_local_read.py``: ``download_response`` (Starlette
``Request``/``StreamingResponse``) stays in ``tempest-fastapi-sdk``.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from typing import Any, BinaryIO

from tempest_common.errors import make_error
from tempest_common.storage._local_base import (
    LOCAL_STORAGE_CHUNK_SIZE,
    LocalObjectNotFoundError,
    _LocalClientSurface,
    _ObjectMeta,
)
from tempest_common.storage.errors import StorageIntegrityError
from tempest_common.storage.local_crypto import EncryptedHeader, block_layout
from tempest_common.storage.s3_client import ObjectStat


class _LocalReadMixin(_LocalClientSurface):
    """Stat and stream stored objects, decrypting when configured."""

    def _read_meta(self, key: str, bucket: str | None) -> _ObjectMeta | None:
        """Load the metadata stored beside an object.

        Args:
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            _ObjectMeta | None: Metadata, or ``None`` when missing or
            unreadable.
        """
        try:
            raw: Any = json.loads(self._meta_path(key, bucket).read_text("utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict):
            return None
        metadata = raw.get("metadata")
        return _ObjectMeta(
            content_type=str(raw.get("content_type") or "application/octet-stream"),
            metadata=(
                {str(k): str(v) for k, v in metadata.items()}
                if isinstance(metadata, dict)
                else {}
            ),
            etag=str(raw.get("etag") or ""),
        )

    def _stat_sync(self, key: str, bucket: str | None) -> ObjectStat:
        """Describe one object; the blocking half of :meth:`stat_object`.

        Args:
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            ObjectStat: Metadata with plaintext ``size`` when encrypted.

        Raises:
            LocalObjectNotFoundError: When the object is not stored.
            StorageIntegrityError: ``"format"`` when an encrypted file's
                header or size is malformed.
        """
        target = self._bucket(bucket)
        path = self.object_path(key, bucket=bucket)
        if not path.is_file():
            raise LocalObjectNotFoundError(target, key)
        info = path.stat()
        size = info.st_size
        if self._cipher is not None:
            with path.open("rb") as handle:
                header = EncryptedHeader.read(handle)
            if header is not None:
                _, size = block_layout(info.st_size - len(header.raw))
        meta = self._read_meta(key, bucket)
        return ObjectStat(
            bucket=target,
            key=key,
            size=size,
            etag=(meta.etag or None) if meta is not None else None,
            content_type=meta.content_type if meta is not None else None,
            last_modified=datetime.fromtimestamp(info.st_mtime, tz=UTC),
            metadata=dict(meta.metadata) if meta is not None else {},
            raw=None,
        )

    async def stat_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
    ) -> ObjectStat:
        """Describe a stored object without reading its body.

        Args:
            key (str): Object key.
            bucket (str | None): Source bucket.

        Returns:
            ObjectStat: Metadata with ``raw=None``.

        Raises:
            LocalObjectNotFoundError: When the object is not stored.
            StorageIntegrityError: ``"format"`` when encrypted metadata is
                malformed.
            ValueError: When the bucket or key is invalid.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        return await asyncio.to_thread(self._stat_sync, key, bucket)

    def _open_sync(self, key: str, bucket: str | None, offset: int) -> BinaryIO:
        """Open an object for reading at ``offset``.

        Args:
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.
            offset (int): First byte to read.

        Returns:
            BinaryIO: Open handle positioned at ``offset``.

        Raises:
            LocalObjectNotFoundError: When the object is not stored.
        """
        path = self.object_path(key, bucket=bucket)
        try:
            handle = path.open("rb")
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
            raise LocalObjectNotFoundError(self._bucket(bucket), key) from None
        handle.seek(offset)
        return handle

    def _open_decrypting_sync(
        self,
        key: str,
        bucket: str | None,
        offset: int,
        length: int | None,
    ) -> tuple[BinaryIO, Iterator[bytes] | None, bytes | None]:
        """Open an object in an encrypted store and verify its first block.

        Args:
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.
            offset (int): First plaintext byte.
            length (int | None): Plaintext bytes to read; ``None`` reads
                to the end.

        Returns:
            tuple[BinaryIO, Iterator[bytes] | None, bytes | None]: Open
            handle, block iterator (``None`` for allowed plaintext) and
            first decrypted block.

        Raises:
            LocalObjectNotFoundError: When the object is not stored.
            StorageIntegrityError: When plaintext is disallowed or
                decryption fails.
        """
        cipher = self._cipher
        assert cipher is not None
        handle = self._open_sync(key, bucket, 0)
        try:
            header = EncryptedHeader.read(handle)
            if header is None:
                if not self.allow_plaintext_read:
                    raise make_error(
                        StorageIntegrityError,
                        details={"reason": "plaintext"},
                    )
                handle.seek(offset)
                return handle, None, None
            reader = cipher.reader(
                handle,
                header,
                file_size=os.fstat(handle.fileno()).st_size,
                object_name=self._object_name(key, bucket),
            )
            blocks = reader.iter_range(offset, length)
            return handle, blocks, next(blocks, None)
        except BaseException:
            handle.close()
            raise

    @staticmethod
    async def _decrypted_chunks(
        handle: BinaryIO,
        blocks: Iterator[bytes],
        first: bytes | None,
        chunk_size: int,
    ) -> AsyncIterator[bytes]:
        """Yield decrypted blocks in ``chunk_size`` slices, then close.

        Args:
            handle (BinaryIO): Open file handle.
            blocks (Iterator[bytes]): Remaining decrypted blocks.
            first (bytes | None): Already-decrypted first block, if any.
            chunk_size (int): Bytes per yielded chunk.

        Yields:
            bytes: Authenticated plaintext chunks.
        """
        try:
            block = first
            while block is not None:
                for start in range(0, len(block), chunk_size):
                    yield block[start : start + chunk_size]
                block = await asyncio.to_thread(next, blocks, None)
        finally:
            await asyncio.to_thread(handle.close)

    @staticmethod
    async def _chunks(
        handle: BinaryIO,
        length: int | None,
        chunk_size: int,
    ) -> AsyncIterator[bytes]:
        """Read ``handle`` in chunks up to ``length`` bytes, then close.

        Args:
            handle (BinaryIO): Open file handle.
            length (int | None): Bytes to read; ``None`` reads to the end.
            chunk_size (int): Bytes per yielded chunk.

        Yields:
            bytes: File chunks in order.
        """
        remaining = length
        try:
            while remaining is None or remaining > 0:
                size = chunk_size if remaining is None else min(chunk_size, remaining)
                chunk = await asyncio.to_thread(handle.read, size)
                if not chunk:
                    return
                if remaining is not None:
                    remaining -= len(chunk)
                yield chunk
        finally:
            await asyncio.to_thread(handle.close)

    async def stream_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        chunk_size: int = LOCAL_STORAGE_CHUNK_SIZE,
        offset: int = 0,
        length: int | None = None,
    ) -> AsyncIterator[bytes]:
        """Open a stored object, or one byte range of it, as a chunk stream.

        Args:
            key (str): Object key.
            bucket (str | None): Source bucket.
            chunk_size (int): Bytes per chunk. Default 64 KiB.
            offset (int): First byte to read.
            length (int | None): Bytes to read from ``offset``; ``None``
                reads to the end.

        Returns:
            AsyncIterator[bytes]: Chunks in order; closes on completion.

        Raises:
            ValueError: When ``offset``, ``length``, ``chunk_size``, bucket
                or key is invalid.
            LocalObjectNotFoundError: When the object is not stored.
            StorageIntegrityError: When encrypted validation fails.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        if offset < 0:
            raise ValueError("offset must be zero or positive")
        if length is not None and length < 1:
            raise ValueError("length must be at least 1; pass None to read to the end")
        if chunk_size < 1:
            raise ValueError("chunk_size must be at least 1")
        if self._cipher is None:
            handle = await asyncio.to_thread(self._open_sync, key, bucket, offset)
            return self._chunks(handle, length, chunk_size)
        handle, blocks, first = await asyncio.to_thread(
            self._open_decrypting_sync, key, bucket, offset, length
        )
        if blocks is None:
            return self._chunks(handle, length, chunk_size)
        return self._decrypted_chunks(handle, blocks, first, chunk_size)


__all__: list[str] = ["_LocalReadMixin"]
