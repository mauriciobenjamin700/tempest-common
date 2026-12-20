"""Persistence contract and local-disk backend for tus 1.0.0 uploads.

:class:`TusStore` is the contract a tus router writes through;
:class:`LocalTusStore` keeps uploads on the server's disk. The S3 backend
is :class:`~tempest_common.storage.tus.S3TusStore`.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from tempest_common.storage.tus.models import TUS_UPLOAD_ID_PATTERN, TusUpload

TUS_STREAM_CHUNK_SIZE: int = 64 * 1024
"""Bytes per chunk :meth:`TusStore.stream` yields by default."""

_DIGEST_LENGTH: int = 64


def valid_upload_id(upload_id: str) -> bool:
    """Whether ``upload_id`` matches :data:`TUS_UPLOAD_ID_PATTERN`.

    Args:
        upload_id (str): Candidate id.

    Returns:
        bool: ``True`` when well-formed.
    """
    return TUS_UPLOAD_ID_PATTERN.fullmatch(upload_id) is not None


def _valid_digest(digest: str) -> bool:
    """Whether ``digest`` is a lowercase SHA-256 hex digest.

    Args:
        digest (str): Candidate digest.

    Returns:
        bool: ``True`` for 64 lowercase hex characters.
    """
    return len(digest) == _DIGEST_LENGTH and all(
        c in "0123456789abcdef" for c in digest
    )


def _atomic_write(target: Path, text: str) -> None:
    """Replace ``target`` with ``text`` via a uniquely named temporary file.

    Args:
        target (Path): File to replace.
        text (str): New file contents.
    """
    descriptor, temporary = tempfile.mkstemp(
        dir=target.parent,
        prefix=f".{target.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


class _KeyedLocks:
    """One :class:`asyncio.Lock` per key, dropped when idle."""

    def __init__(self) -> None:
        """Initialize the empty lock table."""
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    @asynccontextmanager
    async def hold(self, key: str) -> AsyncIterator[None]:
        """Hold the lock of ``key`` for the ``async with`` block.

        Args:
            key (str): Key to serialize on.

        Yields:
            None: While the lock is held.
        """
        lock, users = self._locks.get(key, (asyncio.Lock(), 0))
        self._locks[key] = (lock, users + 1)
        try:
            async with lock:
                yield
        finally:
            current_lock, current_users = self._locks[key]
            if current_users <= 1:
                del self._locks[key]
            else:
                self._locks[key] = (current_lock, current_users - 1)

    @asynccontextmanager
    async def try_hold(self, key: str) -> AsyncIterator[bool]:
        """Hold the lock of ``key`` only if nobody holds or waits on it.

        Args:
            key (str): Key to serialize on.

        Yields:
            bool: ``True`` while held; ``False`` when contended.
        """
        if key in self._locks:
            yield False
            return
        async with self.hold(key):
            yield True


class TusStore(ABC):
    """Persistence contract for tus 1.0.0 resumable uploads."""

    min_chunk_size: int = 0
    """Smallest chunk accepted except the final chunk of an upload."""

    def _upload_locks(self) -> _KeyedLocks:
        """Return this store's per-upload lock table, creating it lazily.

        Returns:
            _KeyedLocks: Lock table shared by routers and :meth:`purge_expired`.
        """
        table = self.__dict__.get("_tus_locks")
        if not isinstance(table, _KeyedLocks):
            table = _KeyedLocks()
            self.__dict__["_tus_locks"] = table
        return table

    @abstractmethod
    async def create(self, upload: TusUpload) -> None:
        """Persist a new upload with no bytes.

        Args:
            upload (TusUpload): Record with ``offset`` 0.
        """

    @abstractmethod
    async def load(self, upload_id: str) -> TusUpload | None:
        """Read an upload's record.

        Args:
            upload_id (str): Upload id.

        Returns:
            TusUpload | None: Record, or ``None`` when absent or malformed.
        """

    @abstractmethod
    async def save(self, upload: TusUpload) -> None:
        """Overwrite an upload's record.

        Args:
            upload (TusUpload): Record to persist.
        """

    @abstractmethod
    async def write(self, upload: TusUpload, data: BinaryIO, size: int) -> None:
        """Store ``size`` bytes of ``data`` at ``upload.offset``.

        Args:
            upload (TusUpload): Upload with current offset.
            data (BinaryIO): Stream positioned at byte 0 of the chunk.
            size (int): Number of bytes to store.
        """

    @abstractmethod
    async def finalize(self, upload: TusUpload) -> None:
        """Assemble stored chunks into the finished file.

        Args:
            upload (TusUpload): Complete upload record.
        """

    async def discard_parts(self, upload: TusUpload) -> None:
        """Drop temporary parts after the complete record is saved.

        Args:
            upload (TusUpload): Complete upload record.
        """
        return None

    @abstractmethod
    def stream(
        self,
        upload_id: str,
        *,
        chunk_size: int = TUS_STREAM_CHUNK_SIZE,
    ) -> AsyncIterator[bytes]:
        """Read a finished upload's bytes.

        Args:
            upload_id (str): Finalized upload id.
            chunk_size (int): Bytes per chunk.

        Returns:
            AsyncIterator[bytes]: File payload in order.
        """

    @abstractmethod
    async def delete(self, upload_id: str) -> None:
        """Remove an upload's bytes, record and idempotency entry.

        Args:
            upload_id (str): Upload id.
        """

    @abstractmethod
    async def list_ids(self) -> list[str]:
        """List ids of every stored upload.

        Returns:
            list[str]: Upload ids; ``[]`` when none exist.
        """

    @abstractmethod
    async def find_idempotent(self, digest: str) -> str | None:
        """Look up the upload created for an ``Idempotency-Key`` digest.

        Args:
            digest (str): SHA-256 hex digest.

        Returns:
            str | None: Upload id, or ``None``.
        """

    @abstractmethod
    async def remember_idempotent(self, digest: str, upload_id: str) -> None:
        """Record which upload an ``Idempotency-Key`` digest produced.

        Args:
            digest (str): SHA-256 hex digest.
            upload_id (str): Upload id.
        """

    async def list_uploads(self) -> list[TusUpload]:
        """Load every stored upload's record.

        Returns:
            list[TusUpload]: Upload records; ``[]`` when none exist.
        """
        uploads: list[TusUpload] = []
        for upload_id in await self.list_ids():
            upload = await self.load(upload_id)
            if upload is not None:
                uploads.append(upload)
        return uploads

    async def purge_expired(self, *, now: datetime | None = None) -> list[str]:
        """Delete every incomplete upload past its ``expires_at``.

        Args:
            now (datetime | None): Reference moment; defaults to UTC now.

        Returns:
            list[str]: Deleted upload ids; ``[]`` when none expired.
        """
        moment = now or datetime.now(UTC)
        locks = self._upload_locks()
        purged: list[str] = []
        for candidate in await self.list_uploads():
            if not candidate.is_expired(moment):
                continue
            async with locks.try_hold(candidate.id) as held:
                if not held:
                    continue
                upload = await self.load(candidate.id)
                if upload is not None and upload.is_expired(moment):
                    await self.delete(upload.id)
                    purged.append(upload.id)
        return purged


class LocalTusStore(TusStore):
    """Keep tus uploads in a local directory of the server.

    Attributes:
        root (Path): Directory created on first use.
    """

    def __init__(self, root: str | Path) -> None:
        """Initialize the store.

        Args:
            root (str | Path): Directory to keep uploads in.
        """
        self.root: Path = Path(root)

    def _record_path(self, upload_id: str) -> Path:
        """Path of an upload's record file.

        Args:
            upload_id (str): Valid upload id.

        Returns:
            Path: ``root/<id>.json``.
        """
        return self.root / f"{upload_id}.json"

    def data_path(self, upload_id: str) -> Path:
        """Path of an upload's bytes on disk.

        Args:
            upload_id (str): Upload id.

        Returns:
            Path: ``root/<id>.bin``.

        Raises:
            ValueError: When ``upload_id`` is invalid.
        """
        if not valid_upload_id(upload_id):
            raise ValueError("invalid tus upload id")
        return self.root / f"{upload_id}.bin"

    def _idempotency_path(self, digest: str) -> Path:
        """Path of an idempotency entry.

        Args:
            digest (str): Valid SHA-256 hex digest.

        Returns:
            Path: ``root/_idempotency/<digest>``.
        """
        return self.root / "_idempotency" / digest

    def _write_record(self, upload: TusUpload) -> None:
        """Write a record atomically.

        Args:
            upload (TusUpload): Upload record.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        target = self._record_path(upload.id)
        _atomic_write(target, upload.to_json())

    async def create(self, upload: TusUpload) -> None:
        """Create the empty data file and record.

        Args:
            upload (TusUpload): New record.

        Raises:
            ValueError: When ``upload.id`` is invalid.
        """
        path = self.data_path(upload.id)

        def _create() -> None:
            self.root.mkdir(parents=True, exist_ok=True)
            path.touch(exist_ok=False)
            self._write_record(upload)

        await asyncio.to_thread(_create)

    async def load(self, upload_id: str) -> TusUpload | None:
        """Read a record from disk.

        Args:
            upload_id (str): Upload id.

        Returns:
            TusUpload | None: Record, or ``None``.
        """
        if not valid_upload_id(upload_id):
            return None
        path = self._record_path(upload_id)

        def _load() -> TusUpload | None:
            try:
                return TusUpload.from_json(path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return None

        return await asyncio.to_thread(_load)

    async def save(self, upload: TusUpload) -> None:
        """Replace a record on disk.

        Args:
            upload (TusUpload): Upload record.

        Raises:
            ValueError: When ``upload.id`` is invalid.
        """
        if not valid_upload_id(upload.id):
            raise ValueError("invalid tus upload id")
        await asyncio.to_thread(self._write_record, upload)

    async def write(self, upload: TusUpload, data: BinaryIO, size: int) -> None:
        """Write bytes at ``upload.offset``, truncating any crashed tail.

        Args:
            upload (TusUpload): Upload record.
            data (BinaryIO): Chunk stream.
            size (int): Bytes to copy.
        """
        path = self.data_path(upload.id)

        def _write() -> None:
            with path.open("r+b") as handle:
                handle.truncate(upload.offset)
                handle.seek(upload.offset)
                remaining = size
                while remaining > 0:
                    block = data.read(min(remaining, TUS_STREAM_CHUNK_SIZE))
                    if not block:
                        raise ValueError("chunk stream ended before its declared size")
                    handle.write(block)
                    remaining -= len(block)
                handle.flush()
                os.fsync(handle.fileno())

        await asyncio.to_thread(_write)

    async def finalize(self, upload: TusUpload) -> None:
        """No-op: the data file is already the finished file.

        Args:
            upload (TusUpload): Complete upload record.
        """
        return None

    async def stream(
        self,
        upload_id: str,
        *,
        chunk_size: int = TUS_STREAM_CHUNK_SIZE,
    ) -> AsyncIterator[bytes]:
        """Read the data file in chunks.

        Args:
            upload_id (str): Upload id.
            chunk_size (int): Bytes per chunk.

        Yields:
            bytes: Next chunk.
        """
        path = self.data_path(upload_id)
        handle = await asyncio.to_thread(path.open, "rb")
        try:
            while True:
                block = await asyncio.to_thread(handle.read, chunk_size)
                if not block:
                    break
                yield block
        finally:
            await asyncio.to_thread(handle.close)

    async def delete(self, upload_id: str) -> None:
        """Remove data file, record and idempotency entry.

        Args:
            upload_id (str): Upload id.
        """
        upload = await self.load(upload_id)
        if not valid_upload_id(upload_id):
            return

        def _delete() -> None:
            if upload is not None and upload.idempotency_digest is not None:
                entry = self._idempotency_path(upload.idempotency_digest)
                try:
                    if entry.read_text(encoding="utf-8") == upload_id:
                        entry.unlink(missing_ok=True)
                except FileNotFoundError:
                    pass
            self.data_path(upload_id).unlink(missing_ok=True)
            self._record_path(upload_id).unlink(missing_ok=True)

        await asyncio.to_thread(_delete)

    async def list_ids(self) -> list[str]:
        """List ids that have a record file.

        Returns:
            list[str]: Sorted ids; ``[]`` when empty or missing.
        """

        def _list() -> list[str]:
            if not self.root.is_dir():
                return []
            return sorted(
                path.stem
                for path in self.root.glob("*.json")
                if valid_upload_id(path.stem)
            )

        return await asyncio.to_thread(_list)

    async def find_idempotent(self, digest: str) -> str | None:
        """Read an idempotency entry.

        Args:
            digest (str): SHA-256 hex digest.

        Returns:
            str | None: Upload id, or ``None``.
        """
        if not _valid_digest(digest):
            return None
        path = self._idempotency_path(digest)

        def _find() -> str | None:
            try:
                return path.read_text(encoding="utf-8").strip() or None
            except FileNotFoundError:
                return None

        return await asyncio.to_thread(_find)

    async def remember_idempotent(self, digest: str, upload_id: str) -> None:
        """Write an idempotency entry atomically.

        Args:
            digest (str): SHA-256 hex digest.
            upload_id (str): Upload id.

        Raises:
            ValueError: When digest or upload id is malformed.
        """
        if not _valid_digest(digest) or not valid_upload_id(upload_id):
            raise ValueError("invalid idempotency digest or upload id")
        path = self._idempotency_path(digest)

        def _remember() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(path, upload_id)

        await asyncio.to_thread(_remember)


__all__: list[str] = [
    "TUS_STREAM_CHUNK_SIZE",
    "LocalTusStore",
    "TusStore",
    "valid_upload_id",
]
