"""Copy the objects of one store into another, verified and resumable.

A database that keeps object keys, not URLs, moves between storage backends
by copying the objects and switching the setting that picks the backend.
:func:`copy_storage` is the copy; :class:`DirectoryObjectSource` lets a plain
folder be its source.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from tempest_common.errors import make_error
from tempest_common.media import guess_media_type
from tempest_common.storage._local_base import LocalObjectNotFoundError
from tempest_common.storage._local_read import _LocalReadMixin
from tempest_common.storage.client import ObjectStorageClient, ReadableObjectStore
from tempest_common.storage.errors import StorageIntegrityError
from tempest_common.storage.s3_client import ObjectStat

_DEFAULT_CONTENT_TYPE: str = "application/octet-stream"
_RENDERED_KEYS: int = 20


@dataclass(frozen=True, slots=True)
class StorageCopyReport:
    """What one :func:`copy_storage` run did, or would do.

    Attributes:
        copied (tuple[str, ...]): Keys copied and verified, in listing
            order. On a dry run, the keys that would be copied.
        skipped (tuple[str, ...]): Keys already at the target, with the same
            size or, under ``compare_content``, with the same bytes.
        copied_bytes (int): Total size of ``copied``.
        dry_run (bool): ``True`` when nothing was written.
    """

    copied: tuple[str, ...]
    skipped: tuple[str, ...]
    copied_bytes: int
    dry_run: bool

    def render(self) -> str:
        """Describe the run in a few lines, for a terminal or a log.

        Returns:
            str: A summary line, then up to 20 of the copied keys.
        """
        verb = "would copy" if self.dry_run else "copied"
        lines = [
            f"{verb} {len(self.copied)} object(s), {self.copied_bytes} byte(s); "
            f"skipped {len(self.skipped)} already at the target"
        ]
        lines.extend(f"  {key}" for key in self.copied[:_RENDERED_KEYS])
        hidden = len(self.copied) - _RENDERED_KEYS
        if hidden > 0:
            lines.append(f"  ... and {hidden} more")
        return "\n".join(lines)


async def copy_storage(
    source: ReadableObjectStore,
    target: ObjectStorageClient,
    *,
    source_bucket: str | None = None,
    target_bucket: str | None = None,
    prefix: str = "",
    dry_run: bool = False,
    compare_content: bool = False,
) -> StorageCopyReport:
    """Copy every object of a bucket from ``source`` to ``target``.

    Works between any two clients, S3 or local, encrypted or not. Objects go
    one at a time, streamed in chunks, with their content type and user
    metadata. Each one is read back from ``target`` and its SHA-256 compared
    with what was read from ``source``.

    Running it again resumes: a key already at the target **with the same
    size** is skipped, without reading either side. Two cases need
    ``compare_content=True``, which reads both sides of those keys and copies
    again the ones whose SHA-256 differs: an object rewritten at the source
    with the same size, and the last object of a process killed after writing
    it and before checking it.

    One call copies one bucket. For a store with several, call it for each
    name of the source's ``list_buckets()``.

    An S3 object stored with ``Content-Encoding: gzip`` is read decoded, so
    it arrives decoded and without that header. Other S3 headers, such as
    ``Cache-Control``, are not part of :class:`ObjectStat` and stay behind.

    The run stops at the first object it cannot copy, and the error carries a
    note (:meth:`BaseException.add_note`) with that key.

    Args:
        source (ReadableObjectStore): Where to read from. Only its read
            methods are used.
        target (ObjectStorageClient): Where to write. Its bucket is created
            when missing.
        source_bucket (str | None): Bucket to read; ``None`` for the
            source's default.
        target_bucket (str | None): Bucket to write; ``None`` uses the name
            in ``source_bucket``, or the target's default when that is
            ``None`` too.
        prefix (str): Only keys starting with it.
        dry_run (bool): ``True`` compares the two sides and writes nothing,
            not even the bucket.
        compare_content (bool): ``True`` skips a key only when both sides
            hold the same bytes. With ``dry_run`` it is an audit: ``copied``
            lists what differs or is missing.

    Returns:
        StorageCopyReport: The keys copied and skipped. Zero-byte keys ending
        in ``/``, the folder markers of S3 consoles, are in neither list.

    Raises:
        StorageIntegrityError: When what the target gives back differs from
            what the source gave, or when the source gave another number of
            bytes than the object's size, with ``reason``
            ``"copy_mismatch"`` and the key in ``failed_keys``. The bad copy
            is not kept, so the next run tries it again.
        FileNotFoundError: When an object disappears from the source during
            the run.
        ValueError: When the target refuses a key the source accepts (the
            local client refuses ``a//b`` or ``../a``), or metadata outside
            ASCII (S3).
    """
    destination = target_bucket if target_bucket is not None else source_bucket
    keys = await source.list_objects(prefix, bucket=source_bucket)
    if not dry_run:
        await target.ensure_bucket(destination)
    present: set[str] = set()
    if not dry_run or await target.bucket_exists(destination):
        present = set(await target.list_objects(prefix, bucket=destination))
    copied: list[str] = []
    skipped: list[str] = []
    copied_bytes = 0
    for key in keys:
        try:
            stat = await source.stat_object(key, bucket=source_bucket)
            if key.endswith("/") and stat.size == 0:
                continue
            if key in present and await _is_at_target(
                source, target, stat, source_bucket, destination, compare_content
            ):
                skipped.append(key)
                continue
            if not dry_run:
                await _copy_object(source, target, stat, source_bucket, destination)
        except Exception as error:
            error.add_note(f"copy_storage stopped at {key!r}")
            raise
        copied.append(key)
        copied_bytes += stat.size
    return StorageCopyReport(
        copied=tuple(copied),
        skipped=tuple(skipped),
        copied_bytes=copied_bytes,
        dry_run=dry_run,
    )


def _is_read_decoded(stat: ObjectStat) -> bool:
    """Tell whether reading an object gives other bytes than the stored ones.

    The ``minio`` client decodes a body stored with ``Content-Encoding``,
    while ``size`` stays the one of the encoded body.

    Args:
        stat (ObjectStat): The object, as its store described it.

    Returns:
        bool: ``True`` when ``size`` says nothing about what is read.
    """
    if stat.raw is None:
        return False
    return any(name.lower() == "content-encoding" for name in stat.raw.metadata or {})


async def _sha256(store: ReadableObjectStore, key: str, bucket: str | None) -> bytes:
    """Digest one object as its store gives it, a chunk at a time.

    Args:
        store (ReadableObjectStore): Where to read from.
        key (str): Object key.
        bucket (str | None): Bucket; ``None`` for the default.

    Returns:
        bytes: The SHA-256 digest.
    """
    digest = hashlib.sha256()
    async for chunk in await store.stream_object(key, bucket=bucket):
        digest.update(chunk)
    return digest.digest()


def _mismatch(message: str, key: str) -> StorageIntegrityError:
    """Build the error of an object whose copy cannot be trusted.

    Args:
        message (str): What did not match.
        key (str): The object, kept out of the message and of ``details``.

    Returns:
        StorageIntegrityError: The error, or its registered subclass.
    """
    error = make_error(
        StorageIntegrityError, message, details={"reason": "copy_mismatch"}
    )
    error.failed_keys = (key,)
    return error


async def _is_at_target(
    source: ReadableObjectStore,
    target: ObjectStorageClient,
    stat: ObjectStat,
    source_bucket: str | None,
    target_bucket: str | None,
    compare_content: bool,
) -> bool:
    """Tell whether an object listed at the target needs no copy.

    Args:
        source (ReadableObjectStore): Where to read from.
        target (ObjectStorageClient): Where the object already is.
        stat (ObjectStat): The object, as the source described it.
        source_bucket (str | None): Bucket at the source.
        target_bucket (str | None): Bucket at the target.
        compare_content (bool): ``True`` compares the bytes even when the
            sizes agree.

    Returns:
        bool: ``True`` when both sides hold the same object.
    """
    if not _is_read_decoded(stat):
        existing = await target.stat_object(stat.key, bucket=target_bucket)
        if existing.size != stat.size:
            return False
        if not compare_content:
            return True
    return await _sha256(source, stat.key, source_bucket) == await _sha256(
        target, stat.key, target_bucket
    )


async def _copy_object(
    source: ReadableObjectStore,
    target: ObjectStorageClient,
    stat: ObjectStat,
    source_bucket: str | None,
    target_bucket: str | None,
) -> None:
    """Copy one object and compare what the target gives back.

    A copy that could not be compared, because reading it back failed or was
    cancelled, is deleted as a wrong one would be: left there, the next run
    would skip it for having the right size.

    Args:
        source (ReadableObjectStore): Where to read from.
        target (ObjectStorageClient): Where to write.
        stat (ObjectStat): The object, as the source described it.
        source_bucket (str | None): Bucket to read.
        target_bucket (str | None): Bucket to write.

    Raises:
        StorageIntegrityError: When the source gives another number of bytes
            than ``stat.size``, which leaves the target as it was, or when
            the copy differs, which deletes it.
    """
    key = stat.key
    sent = hashlib.sha256()

    async def _measured() -> AsyncIterator[bytes]:
        received = 0
        async for chunk in await source.stream_object(key, bucket=source_bucket):
            sent.update(chunk)
            received += len(chunk)
            yield chunk
        if received != stat.size and not _is_read_decoded(stat):
            raise _mismatch("The source object ended at another size", key)

    await target.write_stream(
        key,
        _measured(),
        bucket=target_bucket,
        content_type=stat.content_type or _DEFAULT_CONTENT_TYPE,
        metadata=stat.metadata or None,
    )
    try:
        if await _sha256(target, key, target_bucket) != sent.digest():
            raise _mismatch("The copied object does not match its source", key)
    except (Exception, asyncio.CancelledError) as error:
        await _discard(target, key, target_bucket, error)
        raise


async def _discard(
    target: ObjectStorageClient,
    key: str,
    bucket: str | None,
    error: BaseException,
) -> None:
    """Delete a copy that failed its check, or tell that it stayed.

    Args:
        target (ObjectStorageClient): Where the copy is.
        key (str): Object key.
        bucket (str | None): Bucket at the target.
        error (BaseException): What is about to be raised; it gains a note
            when the store does not delete the copy either.
    """
    try:
        await target.remove_object(key, bucket=bucket)
    except Exception:
        error.add_note(
            f"the unchecked copy of {key!r} could not be deleted from the "
            "target; run again with compare_content=True"
        )


class DirectoryObjectSource:
    """A plain folder, readable by :func:`copy_storage`.

    For files that were written straight to a directory, without
    :class:`~tempest_common.storage.LocalObjectStorageClient`: the key is
    the path relative to the folder, and the content type comes from the
    file name. It has no method that writes.

    Symbolic links are not followed: a link to a file outside the folder is
    not listed, and reading it by key raises ``ValueError``.
    """

    def __init__(self, base_dir: Path | str) -> None:
        """Keep the folder.

        Args:
            base_dir (Path | str): The folder to read.

        Raises:
            NotADirectoryError: When it is not an existing directory.
        """
        self.base_dir: Path = Path(base_dir).resolve()
        if not self.base_dir.is_dir():
            raise NotADirectoryError(f"not a directory: {self.base_dir}")

    @staticmethod
    def _check_bucket(bucket: str | None) -> None:
        """Refuse a bucket name, which a plain folder does not have.

        Args:
            bucket (str | None): The bucket of the call.

        Raises:
            ValueError: When it is not ``None``.
        """
        if bucket is not None:
            raise ValueError(f"a plain folder has no buckets, got {bucket!r}")

    def _path(self, key: str) -> Path:
        """Return where ``key`` lives, refusing one that leaves the folder.

        Args:
            key (str): Path relative to the folder.

        Returns:
            Path: The regular file.

        Raises:
            ValueError: When the key resolves outside the folder.
            LocalObjectNotFoundError: When there is no such file.
        """
        path = (self.base_dir / key).resolve()
        if self.base_dir not in path.parents:
            raise ValueError(f"object path escapes the folder: {key!r}")
        if not path.is_file():
            raise LocalObjectNotFoundError(self.base_dir.name, key)
        return path

    async def list_objects(
        self,
        prefix: str = "",
        *,
        bucket: str | None = None,
        recursive: bool = True,
    ) -> list[str]:
        """List the files under the folder, sorted.

        Args:
            prefix (str): Prefix filter.
            bucket (str | None): Must be ``None``.
            recursive (bool): ``False`` lists one level, with the
                subfolders ending in ``/``.

        Returns:
            list[str]: Paths relative to the folder.

        Raises:
            ValueError: When ``bucket`` is not ``None``.
        """
        self._check_bucket(bucket)

        def _list() -> list[str]:
            keys = [
                path.relative_to(self.base_dir).as_posix()
                for path in self.base_dir.rglob("*")
                if path.is_file() and not path.is_symlink()
            ]
            found = [key for key in keys if key.startswith(prefix)]
            if not recursive:
                cut = len(prefix)
                found = [
                    prefix + head + slash
                    for head, slash, _ in (key[cut:].partition("/") for key in found)
                ]
            return sorted(set(found))

        return await asyncio.to_thread(_list)

    async def stat_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
    ) -> ObjectStat:
        """Describe one file.

        Args:
            key (str): Path relative to the folder.
            bucket (str | None): Must be ``None``.

        Returns:
            ObjectStat: Size, modification time and the content type guessed
            from the name; no ETag and no metadata.

        Raises:
            FileNotFoundError: When there is no such file.
            ValueError: When the key leaves the folder or ``bucket`` is not
                ``None``.
        """
        self._check_bucket(bucket)

        def _stat() -> ObjectStat:
            info = self._path(key).stat()
            return ObjectStat(
                bucket=self.base_dir.name,
                key=key,
                size=info.st_size,
                etag=None,
                content_type=guess_media_type(key),
                last_modified=datetime.fromtimestamp(info.st_mtime, tz=UTC),
                metadata={},
                raw=None,
            )

        return await asyncio.to_thread(_stat)

    async def stream_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        chunk_size: int = 64 * 1024,
        offset: int = 0,
        length: int | None = None,
    ) -> AsyncIterator[bytes]:
        """Read one file, or one byte range of it, in chunks.

        Args:
            key (str): Path relative to the folder.
            bucket (str | None): Must be ``None``.
            chunk_size (int): Bytes per chunk.
            offset (int): First byte to read.
            length (int | None): Bytes to read from ``offset``; ``None``
                reads to the end.

        Returns:
            AsyncIterator[bytes]: The chunks, in order.

        Raises:
            FileNotFoundError: When there is no such file.
            ValueError: When the key leaves the folder or ``bucket`` is not
                ``None``.
        """
        self._check_bucket(bucket)

        def _open() -> BinaryIO:
            handle = self._path(key).open("rb")
            handle.seek(offset)
            return handle

        return _LocalReadMixin._chunks(
            await asyncio.to_thread(_open), length, chunk_size
        )


__all__: list[str] = [
    "DirectoryObjectSource",
    "StorageCopyReport",
    "copy_storage",
]
