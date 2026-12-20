"""Keep tus 1.0.0 uploads in an S3-compatible bucket.

Each accepted ``PATCH`` becomes a chunk object keyed by zero-padded offset,
and the finished file is assembled in :meth:`S3TusStore.finalize` once the
last byte arrives.
"""

from __future__ import annotations

import tempfile
from collections.abc import AsyncIterator
from typing import BinaryIO, Protocol, cast

from tempest_common.storage.tus.models import TusUpload
from tempest_common.storage.tus.store import (
    TUS_STREAM_CHUNK_SIZE,
    TusStore,
    _valid_digest,
    valid_upload_id,
)

TUS_ASSEMBLY_SPOOL_BYTES: int = 8 * 1024 * 1024
"""Bytes :meth:`S3TusStore.finalize` keeps in memory before spooling to disk."""

DEFAULT_S3_TUS_MIN_CHUNK_SIZE: int = 64 * 1024
"""Default smallest non-final chunk :class:`S3TusStore` accepts: 64 KiB."""

_OFFSET_DIGITS: int = 20
_MISSING_CODES: frozenset[str] = frozenset({"NoSuchKey", "NoSuchObject"})


class TusObjectClient(Protocol):
    """The object-storage calls :class:`S3TusStore` makes.

    :class:`~tempest_common.storage.AsyncS3Client`,
    :class:`~tempest_common.storage.BucketRoutedS3Client` and
    :class:`~tempest_common.storage.LocalObjectStorageClient` all satisfy
    it. A missing object must raise :class:`FileNotFoundError` or an error
    whose ``code`` is ``"NoSuchKey"``.
    """

    async def put_object(
        self,
        key: str,
        data: bytes | BinaryIO,
        /,
        *,
        bucket: str | None = None,
        content_type: str = "application/octet-stream",
        length: int | None = None,
    ) -> str:
        """Store one object.

        Args:
            key (str): Object key.
            data (bytes | BinaryIO): Payload.
            bucket (str | None): Target bucket.
            content_type (str): MIME type.
            length (int | None): Payload size, required for a stream.

        Returns:
            str: The ETag.
        """
        ...

    async def stream_object(
        self,
        key: str,
        /,
        *,
        bucket: str | None = None,
        chunk_size: int = 64 * 1024,
    ) -> AsyncIterator[bytes]:
        """Read one object in chunks.

        Args:
            key (str): Object key.
            bucket (str | None): Source bucket.
            chunk_size (int): Bytes per chunk.

        Returns:
            AsyncIterator[bytes]: The payload.
        """
        ...

    async def list_objects(
        self,
        prefix: str = "",
        /,
        *,
        bucket: str | None = None,
    ) -> list[str]:
        """List keys under a prefix, recursively.

        Args:
            prefix (str): Key prefix.
            bucket (str | None): Source bucket.

        Returns:
            list[str]: The keys.
        """
        ...

    async def remove_object(self, key: str, /, *, bucket: str | None = None) -> None:
        """Delete one object; absent is not an error.

        Args:
            key (str): Object key.
            bucket (str | None): Target bucket.
        """
        ...


def _is_missing(error: BaseException) -> bool:
    """Whether an object-storage error means "no such object".

    Args:
        error (BaseException): What the client raised.

    Returns:
        bool: ``True`` for :class:`FileNotFoundError` and S3 ``NoSuchKey``.
    """
    if isinstance(error, FileNotFoundError):
        return True
    return getattr(error, "code", None) in _MISSING_CODES


class S3TusStore(TusStore):
    """Keep tus uploads in an S3-compatible bucket.

    Attributes:
        client (TusObjectClient): Object-storage client.
        bucket (str | None): Optional bucket override.
        prefix (str): Key prefix every object lives under.
        min_chunk_size (int): Smallest non-final chunk accepted.
    """

    def __init__(
        self,
        client: TusObjectClient,
        *,
        bucket: str | None = None,
        prefix: str = "tus/",
        min_chunk_size: int = DEFAULT_S3_TUS_MIN_CHUNK_SIZE,
    ) -> None:
        """Initialize the store.

        Args:
            client (TusObjectClient): Object-storage client.
            bucket (str | None): Optional bucket override.
            prefix (str): Key prefix (trailing ``/`` added if missing).
            min_chunk_size (int): Smallest non-final ``PATCH`` body accepted.
        """
        self.client: TusObjectClient = client
        self.bucket: str | None = bucket
        self.min_chunk_size: int = min_chunk_size
        self.prefix: str = (
            prefix if not prefix or prefix.endswith("/") else f"{prefix}/"
        )

    def _info_key(self, upload_id: str) -> str:
        """Key of an upload's record.

        Args:
            upload_id (str): Valid id.

        Returns:
            str: ``<prefix><id>/info.json``.
        """
        return f"{self.prefix}{upload_id}/info.json"

    def _chunk_prefix(self, upload_id: str) -> str:
        """Key prefix of an upload's chunks.

        Args:
            upload_id (str): Valid id.

        Returns:
            str: ``<prefix><id>/chunks/``.
        """
        return f"{self.prefix}{upload_id}/chunks/"

    def _idempotency_key(self, digest: str) -> str:
        """Key of an idempotency entry.

        Args:
            digest (str): Valid digest.

        Returns:
            str: ``<prefix>_idempotency/<digest>``.
        """
        return f"{self.prefix}_idempotency/{digest}"

    def object_key(self, upload_id: str) -> str:
        """Key of a finished upload's file.

        Args:
            upload_id (str): Upload id.

        Returns:
            str: ``<prefix><id>/data``.

        Raises:
            ValueError: When ``upload_id`` is invalid.
        """
        if not valid_upload_id(upload_id):
            raise ValueError("invalid tus upload id")
        return f"{self.prefix}{upload_id}/data"

    async def _read(self, key: str) -> bytes | None:
        """Read a small object whole.

        Args:
            key (str): Object key.

        Returns:
            bytes | None: Payload, or ``None`` when absent.
        """
        try:
            stream = await self.client.stream_object(key, bucket=self.bucket)
            return b"".join([block async for block in stream])
        except Exception as error:
            if _is_missing(error):
                return None
            raise

    async def create(self, upload: TusUpload) -> None:
        """Write the record of a new upload.

        Args:
            upload (TusUpload): New record.
        """
        await self.save(upload)

    async def load(self, upload_id: str) -> TusUpload | None:
        """Read a record from the bucket.

        Args:
            upload_id (str): Upload id.

        Returns:
            TusUpload | None: Record, or ``None``.
        """
        if not valid_upload_id(upload_id):
            return None
        raw = await self._read(self._info_key(upload_id))
        return None if raw is None else TusUpload.from_json(raw)

    async def save(self, upload: TusUpload) -> None:
        """Overwrite a record in the bucket.

        Args:
            upload (TusUpload): Upload record.

        Raises:
            ValueError: When ``upload.id`` is invalid.
        """
        if not valid_upload_id(upload.id):
            raise ValueError("invalid tus upload id")
        await self.client.put_object(
            self._info_key(upload.id),
            upload.to_json().encode("utf-8"),
            bucket=self.bucket,
            content_type="application/json",
        )

    async def write(self, upload: TusUpload, data: BinaryIO, size: int) -> None:
        """Store a chunk as its own object, keyed by offset.

        Args:
            upload (TusUpload): Upload record.
            data (BinaryIO): Chunk stream.
            size (int): Bytes in it.
        """
        if size == 0:
            return
        key = f"{self._chunk_prefix(upload.id)}{upload.offset:0{_OFFSET_DIGITS}d}"
        await self.client.put_object(key, data, bucket=self.bucket, length=size)

    async def finalize(self, upload: TusUpload) -> None:
        """Concatenate stored chunks into ``<prefix><id>/data``.

        Args:
            upload (TusUpload): Complete upload record.

        Raises:
            RuntimeError: When stored chunks do not cover ``upload.length``.
        """
        chunk_prefix = self._chunk_prefix(upload.id)
        keys = sorted(await self.client.list_objects(chunk_prefix, bucket=self.bucket))
        by_offset: dict[int, str] = {}
        for key in keys:
            suffix = key[len(chunk_prefix) :]
            if suffix.isdigit():
                by_offset[int(suffix)] = key
        with tempfile.SpooledTemporaryFile(max_size=TUS_ASSEMBLY_SPOOL_BYTES) as spool:
            position = 0
            while position < upload.length:
                chunk_key = by_offset.get(position)
                if chunk_key is None:
                    raise RuntimeError(
                        f"tus upload {upload.id} is missing bytes at {position}"
                    )
                stream = await self.client.stream_object(chunk_key, bucket=self.bucket)
                async for block in stream:
                    spool.write(block)
                    position += len(block)
            if position != upload.length:
                raise RuntimeError(f"tus upload {upload.id} chunks overrun its length")
            spool.seek(0)
            await self.client.put_object(
                self.object_key(upload.id),
                cast(BinaryIO, spool),
                bucket=self.bucket,
                length=upload.length,
            )

    async def discard_parts(self, upload: TusUpload) -> None:
        """Delete chunk objects of a complete upload.

        Args:
            upload (TusUpload): Complete upload record.
        """
        keys = await self.client.list_objects(
            self._chunk_prefix(upload.id), bucket=self.bucket
        )
        for key in keys:
            await self.client.remove_object(key, bucket=self.bucket)

    async def stream(
        self,
        upload_id: str,
        *,
        chunk_size: int = TUS_STREAM_CHUNK_SIZE,
    ) -> AsyncIterator[bytes]:
        """Read a finished upload's file from the bucket.

        Args:
            upload_id (str): Upload id.
            chunk_size (int): Bytes per chunk.

        Yields:
            bytes: Next chunk.
        """
        source = await self.client.stream_object(
            self.object_key(upload_id),
            bucket=self.bucket,
            chunk_size=chunk_size,
        )
        async for block in source:
            yield block

    async def delete(self, upload_id: str) -> None:
        """Remove every object of the upload and its idempotency entry.

        Args:
            upload_id (str): Upload id.
        """
        if not valid_upload_id(upload_id):
            return
        upload = await self.load(upload_id)
        if upload is not None and upload.idempotency_digest is not None:
            key = self._idempotency_key(upload.idempotency_digest)
            current = await self._read(key)
            if current is not None and current.decode("utf-8") == upload_id:
                await self.client.remove_object(key, bucket=self.bucket)
        keys = await self.client.list_objects(
            f"{self.prefix}{upload_id}/", bucket=self.bucket
        )
        for key in keys:
            await self.client.remove_object(key, bucket=self.bucket)

    async def list_ids(self) -> list[str]:
        """List ids that have a record object.

        Returns:
            list[str]: Sorted upload ids; ``[]`` when none exist.
        """
        keys = await self.client.list_objects(self.prefix, bucket=self.bucket)
        ids: set[str] = set()
        for key in keys:
            relative = key[len(self.prefix) :]
            upload_id, _, rest = relative.partition("/")
            if rest == "info.json" and valid_upload_id(upload_id):
                ids.add(upload_id)
        return sorted(ids)

    async def find_idempotent(self, digest: str) -> str | None:
        """Read an idempotency entry from the bucket.

        Args:
            digest (str): SHA-256 hex digest.

        Returns:
            str | None: Upload id, or ``None``.
        """
        if not _valid_digest(digest):
            return None
        raw = await self._read(self._idempotency_key(digest))
        return None if raw is None else raw.decode("utf-8").strip() or None

    async def remember_idempotent(self, digest: str, upload_id: str) -> None:
        """Write an idempotency entry to the bucket.

        Args:
            digest (str): SHA-256 hex digest.
            upload_id (str): Upload id.

        Raises:
            ValueError: When digest or upload id is malformed.
        """
        if not _valid_digest(digest) or not valid_upload_id(upload_id):
            raise ValueError("invalid idempotency digest or upload id")
        await self.client.put_object(
            self._idempotency_key(digest),
            upload_id.encode("utf-8"),
            bucket=self.bucket,
            content_type="text/plain",
        )


__all__: list[str] = [
    "DEFAULT_S3_TUS_MIN_CHUNK_SIZE",
    "TUS_ASSEMBLY_SPOOL_BYTES",
    "S3TusStore",
    "TusObjectClient",
]
