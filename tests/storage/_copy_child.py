"""Programs the copy tests run in a process of their own.

``bounded`` copies an object bigger than the memory the process may still
take. ``killed`` dies halfway through an object, as a process whose machine
goes down.
"""

from __future__ import annotations

import asyncio
import json
import os
import resource
import signal
import subprocess
import sys
import threading
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tempest_common.storage import ObjectStorageClient, copy_storage
from tests.storage._s3_fakes import local_client
from tests.storage._s3_server import build_client

BUCKET: str = "child"
MEBIBYTE: int = 1024 * 1024
REPO_ROOT: Path = Path(__file__).resolve().parents[2]


def open_store(where: str, root: Path) -> ObjectStorageClient:
    """Open one side of a copy, with :data:`BUCKET` as its default bucket.

    Args:
        where (str): ``local`` or ``encrypted``, a store under ``root``, or
            the ``host:port`` of an S3 server.
        root (Path): Folder of the local stores.

    Returns:
        ObjectStorageClient: The client.
    """
    if ":" in where:
        return build_client(where, BUCKET)
    keys = {"k1": b"k" * 32} if where == "encrypted" else None
    return local_client(root / where, BUCKET, encryption_keys=keys)


def run_child(program: str, *arguments: object) -> subprocess.CompletedProcess[str]:
    """Run one of the programs of this module and wait for it.

    Args:
        program (str): ``bounded`` or ``killed``.
        *arguments (object): Its arguments, in order.

    Returns:
        subprocess.CompletedProcess[str]: How it ended and what it printed.
    """
    return subprocess.run(
        [sys.executable, "-m", __name__, program, *map(str, arguments)],
        cwd=REPO_ROOT,
        env={**os.environ, "MALLOC_ARENA_MAX": "2"},
        capture_output=True,
        text=True,
        timeout=240,
    )


def _limit_memory(headroom: int) -> None:
    """Let this process take ``headroom`` bytes more, and nothing past that."""
    pages = int(Path("/proc/self/statm").read_text().split()[0])
    ceiling = pages * resource.getpagesize() + headroom
    resource.setrlimit(resource.RLIMIT_AS, (ceiling, ceiling))


async def _pieces(mebibytes: int) -> AsyncIterator[bytes]:
    for index in range(mebibytes):
        yield bytes([index % 251]) * MEBIBYTE


async def bounded(
    source_at: str, target_at: str, root: str, mebibytes: str, headroom: str
) -> None:
    """Copy one object under a memory limit it does not fit in.

    A small copy runs first, so every import and thread is already paid for
    when the limit is set. After the copy, the same process tries to hold the
    object whole, which is what the limit must refuse.

    Args:
        source_at (str): Where to copy from, as in :func:`open_store`.
        target_at (str): Where to copy to.
        root (str): Folder of the local stores.
        mebibytes (str): Size of the object.
        headroom (str): Mebibytes the process may still take.
    """
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(2))
    source = open_store(source_at, Path(root))
    target = open_store(target_at, Path(root))
    await source.ensure_bucket()
    await source.put_object("warm-up", b"x" * MEBIBYTE)
    await copy_storage(source, target, prefix="warm-up")
    await source.write_stream(
        "large", _pieces(int(mebibytes)), content_type="application/x-onnx"
    )
    _limit_memory(int(headroom) * MEBIBYTE)
    report = await copy_storage(source, target, prefix="large")
    try:
        chunks = [chunk async for chunk in await target.stream_object("large")]
        fits = len(b"".join(chunks)) > 0
    except MemoryError:
        fits = False
    stat = await target.stat_object("large")
    print(
        json.dumps(
            {
                "copied": report.copied,
                "size": stat.size,
                "content_type": stat.content_type,
                "fits_in_memory": fits,
            }
        )
    )


async def killed(source_at: str, target_at: str, root: str, doomed: str) -> None:
    """Copy until ``doomed`` is halfway through, then die without a cleanup.

    Args:
        source_at (str): Where to copy from, as in :func:`open_store`.
        target_at (str): Where to copy to.
        root (str): Folder of the local stores.
        doomed (str): The key being read when the process dies.
    """
    source = open_store(source_at, Path(root))
    healthy = source.stream_object

    async def dying(key: str, *, bucket: str | None = None) -> AsyncIterator[bytes]:
        async def parts() -> AsyncIterator[bytes]:
            async for chunk in await healthy(key, bucket=bucket):
                yield chunk
                if key == doomed:
                    os.kill(os.getpid(), signal.SIGKILL)

        return parts()

    source.stream_object = dying  # type: ignore[method-assign, assignment]
    await copy_storage(source, open_store(target_at, Path(root)))


if __name__ == "__main__":
    threading.stack_size(512 * 1024)
    asyncio.run({"bounded": bounded, "killed": killed}[sys.argv[1]](*sys.argv[2:]))
