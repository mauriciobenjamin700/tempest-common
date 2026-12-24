"""Streamed SHA-256 digests of files and stored objects, memoized or not.

* :func:`read_file_digest` — ``(sha256, size)`` of a file, read again on
  every call. Synchronous: the one to use on a file that may change.
* :func:`file_digest` / :func:`object_digest` — the same pair for an
  **immutable** source, memoized in a process-local dict keyed by the file
  path or by ``(bucket, key)``, so only the first call reads the bytes.

All of them read in 1 MiB chunks: the whole payload is never held in memory.
"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tempest_common.storage._download import DownloadableStore

_CHUNK_SIZE: int = 1024 * 1024

_file_cache: dict[str, tuple[str, int]] = {}
_object_cache: dict[tuple[str, str], tuple[str, int]] = {}


def read_file_digest(path: str | Path) -> tuple[str, int]:
    """Compute ``(sha256, size)`` of a file by streaming it, not memoized.

    Synchronous on purpose: from async code call it through
    ``asyncio.to_thread``, or use :func:`file_digest` when the file never
    changes.

    Args:
        path (str | Path): The file to digest.

    Returns:
        tuple[str, int]: The lowercase hex SHA-256, equal to ``sha256sum``,
        and the size in bytes.

    Raises:
        OSError: When the file cannot be read.
    """
    digest = hashlib.sha256()
    size = 0
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


async def file_digest(path: str | Path) -> tuple[str, int]:
    """Return the streamed ``(sha256, size)`` of an immutable file, memoized.

    The file read runs in a worker thread (``asyncio.to_thread``) so the
    event loop stays responsive. The result is cached by the path as given,
    so repeat calls never re-read the file: a file rewritten in place keeps
    answering its first digest. Use :func:`read_file_digest` for those.

    Args:
        path (str | Path): Path to the file to digest.

    Returns:
        tuple[str, int]: The hex SHA-256 and the size in bytes.

    Raises:
        OSError: When the file cannot be read; nothing is cached.
    """
    key = str(path)
    cached = _file_cache.get(key)
    if cached is None:
        cached = await asyncio.to_thread(read_file_digest, Path(path))
        _file_cache[key] = cached
    return cached


async def object_digest(
    client: DownloadableStore,
    bucket: str,
    key: str,
) -> tuple[str, int]:
    """Return the streamed ``(sha256, size)`` of an immutable object, memoized.

    Streams the object chunk by chunk (never loading the whole payload into
    memory) and caches the result by ``(bucket, key)``. The client is not
    part of the cache key: two stores holding different bytes under the same
    ``(bucket, key)`` share the first digest computed.

    Args:
        client (DownloadableStore): The object-storage client.
        bucket (str): The bucket the object lives in.
        key (str): The object key.

    Returns:
        tuple[str, int]: The hex SHA-256 and the size in bytes.
    """
    cache_key = (bucket, key)
    cached = _object_cache.get(cache_key)
    if cached is None:
        digest = hashlib.sha256()
        size = 0
        stream = await client.stream_object(key, bucket=bucket, chunk_size=_CHUNK_SIZE)
        async for chunk in stream:
            digest.update(chunk)
            size += len(chunk)
        cached = (digest.hexdigest(), size)
        _object_cache[cache_key] = cached
    return cached


__all__: list[str] = [
    "file_digest",
    "object_digest",
    "read_file_digest",
]
