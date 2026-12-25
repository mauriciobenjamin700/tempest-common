"""The common client surface against a real S3 server.

Opt-in (``make test-docker``). The offline fake proves the call shape; this
proves the store agrees: ``ensure_bucket`` and ``write_stream`` answer like
the local client, ``copy_storage`` moves a multipart-sized object both ways
with its content type and metadata, under a memory limit smaller than the
object and after a ``SIGKILL``, and ``StoredPathLayout`` signs a link that
really downloads.
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import resource
import signal
import time
from collections.abc import AsyncIterator, Iterator
from multiprocessing import get_context
from pathlib import Path

import httpx
import pytest

from tempest_common.errors import PayloadTooLargeError
from tempest_common.storage import (
    ObjectUploadStorage,
    ReadableObjectStore,
    StorageError,
    StoredPathKind,
    StoredPathLayout,
    copy_storage,
)
from tests.storage._copy_child import open_store, run_child
from tests.storage._s3_fakes import local_client
from tests.storage._s3_server import build_client, s3_server

CONTAINER: str = "tempest-common-object-storage-probe"
MEBIBYTE: int = 1024 * 1024
LARGE_MEBIBYTES: int = 200
LIMITED_MEBIBYTES: int = 300
HEADROOM_MEBIBYTES: int = 128
WORKERS: int = 8

pytestmark = pytest.mark.docker


@pytest.fixture(scope="module")
def s3_endpoint() -> Iterator[str]:
    """Yield the ``host:port`` of a real S3 server.

    Yields:
        str: The endpoint the client connects to.
    """
    with s3_server(CONTAINER) as endpoint:
        yield endpoint


async def _large() -> AsyncIterator[bytes]:
    for index in range(LARGE_MEBIBYTES):
        yield bytes([index % 251]) * MEBIBYTE


async def _digest(store: ReadableObjectStore, key: str) -> str:
    digest = hashlib.sha256()
    async for chunk in await store.stream_object(key):
        digest.update(chunk)
    return digest.hexdigest()


def _ensure_at(endpoint: str, bucket: str, start: float) -> bool:
    time.sleep(max(0.0, start - time.time()))
    return asyncio.run(build_client(endpoint, bucket).ensure_bucket())


def test_workers_booting_together_create_the_bucket_once(s3_endpoint: str) -> None:
    with get_context("spawn").Pool(WORKERS) as pool:
        pool.starmap(_ensure_at, [(s3_endpoint, "warm", 0.0)] * WORKERS, chunksize=1)
        together = time.time() + 0.5
        answers = pool.starmap(
            _ensure_at, [(s3_endpoint, "raced", together)] * WORKERS, chunksize=1
        )
    assert sorted(answers) == [False] * (WORKERS - 1) + [True]


async def test_buckets_and_refused_uploads(s3_endpoint: str) -> None:
    client = build_client(s3_endpoint, "uploads")
    assert await client.bucket_exists() is False
    assert await client.ensure_bucket() is True
    assert await client.ensure_bucket() is False
    storage = ObjectUploadStorage(client)
    with pytest.raises(PayloadTooLargeError):
        await storage.write_stream("big", _large(), max_size_bytes=3 * MEBIBYTE)
    assert await client.list_objects() == []
    assert await storage.exists("big") is False
    assert await storage.delete("big") is False


async def test_copies_both_ways_without_holding_the_object(
    s3_endpoint: str, tmp_path: Path
) -> None:
    first = local_client(tmp_path / "first", "copied")
    remote = build_client(s3_endpoint, "copied")
    second = local_client(tmp_path / "second", "copied")
    await first.write_stream(
        "models/large.onnx",
        _large(),
        content_type="application/x-onnx",
        metadata={"version": "3"},
    )
    await first.put_object("a.txt", b"small", content_type="text/plain")
    await first.put_object("empty", b"")
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    up = await copy_storage(first, remote)
    down = await copy_storage(remote, second)
    grown = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before) / 1024
    assert set(up.copied) == set(down.copied) == {"models/large.onnx", "a.txt", "empty"}
    assert await _digest(second, "models/large.onnx") == await _digest(
        first, "models/large.onnx"
    )
    stat = await second.stat_object("models/large.onnx")
    assert (stat.content_type, stat.metadata) == (
        "application/x-onnx",
        {"version": "3"},
    )
    assert grown < LARGE_MEBIBYTES / 2, f"peak memory grew {grown:.0f} MiB"
    assert (await copy_storage(first, remote)).copied == ()
    assert (await copy_storage(remote, second)).copied == ()


@pytest.mark.parametrize("to_s3", [True, False], ids=["to-s3", "from-s3"])
def test_copies_an_object_bigger_than_the_memory_it_may_take(
    to_s3: bool, s3_endpoint: str, tmp_path: Path
) -> None:
    """The ``minio`` client alone buffers three parts of 10 MiB at a time."""
    ends = ("local", s3_endpoint) if to_s3 else (s3_endpoint, "local")
    child = run_child("bounded", *ends, tmp_path, LIMITED_MEBIBYTES, HEADROOM_MEBIBYTES)
    assert child.returncode == 0, child.stderr
    assert json.loads(child.stdout) == {
        "copied": ["large"],
        "size": LIMITED_MEBIBYTES * MEBIBYTE,
        "content_type": "application/x-onnx",
        "fits_in_memory": False,
    }


async def test_a_killed_run_is_resumed_where_it_stopped(
    s3_endpoint: str, tmp_path: Path
) -> None:
    source = open_store("local", tmp_path)
    keys = [f"killed/{index}.bin" for index in range(5)]
    for index, key in enumerate(keys):
        await source.put_object(key, bytes([index]) * 200_000)
    child = run_child("killed", "local", s3_endpoint, tmp_path, keys[2])
    assert child.returncode == -signal.SIGKILL, child.stderr
    target = open_store(s3_endpoint, tmp_path)
    assert await target.list_objects("killed/") == keys[:2]
    report = await copy_storage(source, target)
    assert (report.skipped, report.copied) == (tuple(keys[:2]), tuple(keys[2:]))
    audit = await copy_storage(source, target, dry_run=True, compare_content=True)
    assert (audit.skipped, audit.copied) == (tuple(keys), ())


async def test_an_object_stored_compressed_arrives_decoded(
    s3_endpoint: str, tmp_path: Path
) -> None:
    source = build_client(s3_endpoint, "compressed")
    target = local_client(tmp_path, "compressed")
    body = b"hello world" * 1000
    await source.ensure_bucket()
    await source.put_object(
        "app.js",
        gzip.compress(body),
        content_type="text/javascript",
        metadata={"Content-Encoding": "gzip"},
    )
    assert (await copy_storage(source, target)).copied == ("app.js",)
    assert await _digest(target, "app.js") == hashlib.sha256(body).hexdigest()
    assert (await copy_storage(source, target)).skipped == ("app.js",)


async def test_layout_saves_links_and_audits(s3_endpoint: str) -> None:
    client = build_client(s3_endpoint, "unused")
    layout = StoredPathLayout(
        client, {"documents": StoredPathKind(path_prefix="/documents/", bucket="docs")}
    )
    with pytest.raises(StorageError):
        await layout.save("documents", b"%PDF", "application/pdf")
    with pytest.raises(StorageError):
        await layout.find_missing(["/documents/x"])
    assert await layout.ensure_buckets() == ["docs"]
    assert await layout.ensure_buckets() == []
    paths = [
        await layout.save("documents", b"%PDF", "application/pdf", name=name)
        for name in ("ação 1.pdf", "2026/a%20b.pdf", "100%.pdf")
    ]
    async with httpx.AsyncClient() as http:
        for path in paths:
            answer = await http.get(await layout.link(path))
            assert (answer.status_code, answer.content) == (200, b"%PDF")
            assert answer.headers["content-type"] == "application/pdf"
    assert await layout.find_missing([*paths, "/documents/x"]) == ["/documents/x"]
