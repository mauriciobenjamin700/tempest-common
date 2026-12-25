"""``copy_storage`` between the local and the S3 client, both ways."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest

from tempest_common.errors import register_error_class
from tempest_common.storage import (
    DirectoryObjectSource,
    LocalObjectStorageClient,
    ObjectStat,
    ObjectStorageClient,
    ReadableObjectStore,
    StorageCopyReport,
    StorageError,
    StorageIntegrityError,
    copy_storage,
)
from tests.storage._s3_fakes import fake_s3_client, local_client

Pair = tuple[ObjectStorageClient, ObjectStorageClient]


def _pairs(tmp_path: Path) -> dict[str, Callable[[], Pair]]:
    return {
        "local-to-s3": lambda: (local_client(tmp_path / "a"), fake_s3_client()[0]),
        "s3-to-local": lambda: (fake_s3_client()[0], local_client(tmp_path / "a")),
        "local-to-encrypted": lambda: (
            local_client(tmp_path / "a"),
            local_client(tmp_path / "b", encryption_keys={"k1": b"k" * 32}),
        ),
        "encrypted-to-s3": lambda: (
            local_client(tmp_path / "a", encryption_keys={"k1": b"k" * 32}),
            fake_s3_client()[0],
        ),
    }


@pytest.fixture(
    params=["local-to-s3", "s3-to-local", "local-to-encrypted", "encrypted-to-s3"]
)
def pair(request: pytest.FixtureRequest, tmp_path: Path) -> Pair:
    return _pairs(tmp_path)[request.param]()


class ReadOnly:
    """A source with the three read methods and nothing else."""

    def __init__(self, inner: ReadableObjectStore) -> None:
        self._inner: ReadableObjectStore = inner
        self.read: list[str] = []

    async def list_objects(
        self, prefix: str = "", *, bucket: str | None = None, recursive: bool = True
    ) -> list[str]:
        return await self._inner.list_objects(
            prefix, bucket=bucket, recursive=recursive
        )

    async def stat_object(self, key: str, *, bucket: str | None = None) -> ObjectStat:
        return await self._inner.stat_object(key, bucket=bucket)

    async def stream_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        chunk_size: int = 64 * 1024,
        offset: int = 0,
        length: int | None = None,
    ) -> AsyncIterator[bytes]:
        self.read.append(key)
        return await self._inner.stream_object(
            key, bucket=bucket, chunk_size=chunk_size, offset=offset, length=length
        )


class CutShort(ReadOnly):
    """A source whose stream ends after three bytes, without an error."""

    async def stream_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        chunk_size: int = 64 * 1024,
        offset: int = 0,
        length: int | None = None,
    ) -> AsyncIterator[bytes]:
        del length
        return await super().stream_object(
            key, bucket=bucket, chunk_size=chunk_size, offset=offset, length=3
        )


async def _dropped(key: str, *, bucket: str | None = None) -> AsyncIterator[bytes]:
    """Stand in for a ``stream_object`` whose connection falls midway."""

    async def parts() -> AsyncIterator[bytes]:
        yield b"r"
        raise ConnectionResetError("the network went away")

    del key, bucket
    return parts()


async def _read(client: ReadableObjectStore, key: str) -> bytes:
    return b"".join([part async for part in await client.stream_object(key)])


async def _fill(client: ObjectStorageClient) -> None:
    await client.put_object(
        "images/a.png", b"png", content_type="image/png", metadata={"owner": "7"}
    )
    await client.put_object("docs/b.pdf", b"%PDF" * 40_000, content_type="x/pdf")
    await client.put_object("empty", b"")


async def test_copies_bytes_type_and_metadata(pair: Pair) -> None:
    source, target = pair
    await _fill(source)
    report = await copy_storage(ReadOnly(source), target)
    assert sorted(report.copied) == ["docs/b.pdf", "empty", "images/a.png"]
    assert report.skipped == ()
    assert report.copied_bytes == 160_003
    for key in report.copied:
        assert await _read(target, key) == await _read(source, key)
        before = await source.stat_object(key)
        after = await target.stat_object(key)
        assert (after.size, after.content_type, after.metadata) == (
            before.size,
            before.content_type,
            before.metadata,
        )


async def test_a_second_run_reads_nothing(pair: Pair) -> None:
    source, target = pair
    await _fill(source)
    await copy_storage(source, target)
    again = ReadOnly(source)
    report = await copy_storage(again, target)
    assert report.copied == ()
    assert sorted(report.skipped) == ["docs/b.pdf", "empty", "images/a.png"]
    assert again.read == []


async def test_continues_after_an_interruption(pair: Pair) -> None:
    source, target = pair
    await _fill(source)
    keys = await source.list_objects()

    class Dropping(ReadOnly):
        async def stream_object(
            self,
            key: str,
            *,
            bucket: str | None = None,
            chunk_size: int = 64 * 1024,
            offset: int = 0,
            length: int | None = None,
        ) -> AsyncIterator[bytes]:
            if len(self.read) == 1:
                raise ConnectionResetError
            return await super().stream_object(
                key, bucket=bucket, chunk_size=chunk_size, offset=offset, length=length
            )

    with pytest.raises(ConnectionResetError):
        await copy_storage(Dropping(source), target)
    assert await target.list_objects() == keys[:1]
    report = await copy_storage(source, target)
    assert (report.skipped, report.copied) == (tuple(keys[:1]), tuple(keys[1:]))


async def test_a_size_difference_is_copied_again(pair: Pair) -> None:
    source, target = pair
    await source.put_object("a", b"new content")
    await target.put_object("a", b"old")
    assert (await copy_storage(source, target)).copied == ("a",)
    assert await _read(target, "a") == b"new content"


async def test_dry_run_writes_nothing_not_even_the_bucket(pair: Pair) -> None:
    source, target = pair
    await _fill(source)
    report = await copy_storage(source, target, dry_run=True)
    assert report.dry_run is True
    assert len(report.copied) == 3
    assert await target.bucket_exists() is False
    await target.put_object("empty", b"")
    report = await copy_storage(source, target, dry_run=True)
    assert report.skipped == ("empty",)
    assert await target.list_objects() == ["empty"]


async def test_prefix_and_buckets(pair: Pair) -> None:
    source, target = pair
    await source.put_object("in/a", b"1", bucket="models")
    await source.put_object("out/b", b"2", bucket="models")
    await copy_storage(source, target, source_bucket="models", prefix="in/")
    assert await target.list_objects(bucket="models") == ["in/a"]
    await copy_storage(source, target, source_bucket="models", target_bucket="other")
    assert sorted(await target.list_objects(bucket="other")) == ["in/a", "out/b"]


async def test_an_empty_source_creates_the_bucket(pair: Pair) -> None:
    source, target = pair
    await source.ensure_bucket()
    report = await copy_storage(source, target)
    assert (report.copied, report.skipped) == ((), ())
    assert await target.bucket_exists() is True


async def test_a_divergent_copy_raises_and_is_deleted(
    pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, target = pair
    await source.put_object("a", b"right")
    healthy = target.stream_object

    async def corrupted(key: str, *, bucket: str | None = None) -> AsyncIterator[bytes]:
        async def parts() -> AsyncIterator[bytes]:
            yield b"wrong"

        return parts()

    monkeypatch.setattr(target, "stream_object", corrupted)
    with pytest.raises(StorageIntegrityError) as caught:
        await copy_storage(source, target)
    assert caught.value.reason == "copy_mismatch"
    assert caught.value.failed_keys == ("a",)
    assert caught.value.details == {"reason": "copy_mismatch"}
    assert await target.list_objects() == []
    monkeypatch.setattr(target, "stream_object", healthy)
    assert (await copy_storage(source, target)).copied == ("a",)


class TestNothingUncheckedIsLeftBehind:
    async def test_a_source_cut_short_keeps_what_the_target_had(
        self, pair: Pair
    ) -> None:
        source, target = pair
        await source.put_object("a", b"0123456789")
        await target.put_object("a", b"old")
        with pytest.raises(StorageIntegrityError) as caught:
            await copy_storage(CutShort(source), target)
        assert caught.value.failed_keys == ("a",)
        assert caught.value.details == {"reason": "copy_mismatch"}
        assert await _read(target, "a") == b"old"
        assert (await copy_storage(source, target)).copied == ("a",)

    async def test_a_check_that_fails_deletes_the_copy(
        self, pair: Pair, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        source, target = pair
        await source.put_object("a", b"right")
        with monkeypatch.context() as broken:
            broken.setattr(target, "stream_object", _dropped)
            with pytest.raises(ConnectionResetError):
                await copy_storage(source, target)
        assert await target.list_objects() == []
        assert (await copy_storage(source, target)).copied == ("a",)

    async def test_a_cancelled_check_deletes_the_copy(
        self, pair: Pair, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        source, target = pair
        await source.put_object("a", b"right")
        checking = asyncio.Event()

        async def stuck(key: str, *, bucket: str | None = None) -> AsyncIterator[bytes]:
            checking.set()
            await asyncio.Event().wait()
            return await _dropped(key, bucket=bucket)

        monkeypatch.setattr(target, "stream_object", stuck)
        run = asyncio.create_task(copy_storage(source, target))
        await checking.wait()
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run
        assert await target.list_objects() == []

    async def test_an_unchecked_copy_that_stays_is_announced(
        self, pair: Pair, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def unreachable(key: str, *, bucket: str | None = None) -> None:
            raise ConnectionRefusedError(key, bucket)

        source, target = pair
        await source.put_object("a", b"right")
        with monkeypatch.context() as broken:
            broken.setattr(target, "stream_object", _dropped)
            broken.setattr(target, "remove_object", unreachable)
            with pytest.raises(ConnectionResetError) as caught:
                await copy_storage(source, target)
        assert "compare_content=True" in "".join(caught.value.__notes__)
        assert await target.list_objects() == ["a"]
        await target.put_object("a", b"wrong")
        assert (await copy_storage(source, target)).skipped == ("a",)
        report = await copy_storage(source, target, compare_content=True)
        assert report.copied == ("a",)
        assert await _read(target, "a") == b"right"

    async def test_the_error_names_the_object_it_stopped_at(
        self, pair: Pair, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def refused(key: str, *_: object, **__: object) -> str:
            raise ValueError("unsupported metadata value")

        source, target = pair
        await source.put_object("docs/b.pdf", b"right")
        monkeypatch.setattr(target, "write_stream", refused)
        with pytest.raises(ValueError, match="unsupported") as caught:
            await copy_storage(source, target)
        assert "'docs/b.pdf'" in "".join(caught.value.__notes__)

    async def test_a_missing_source_bucket_leaves_the_target_alone(
        self, tmp_path: Path
    ) -> None:
        source, _ = fake_s3_client()
        target = local_client(tmp_path)
        with pytest.raises(StorageError):
            await copy_storage(source, target, source_bucket="typo")
        assert await target.list_buckets() == []


class TestCompareContent:
    async def test_finds_a_change_of_the_same_size(self, pair: Pair) -> None:
        source, target = pair
        await _fill(source)
        await copy_storage(source, target)
        await source.put_object("images/a.png", b"PNG", content_type="image/png")
        assert (await copy_storage(source, target)).copied == ()

        plan = await copy_storage(source, target, dry_run=True, compare_content=True)
        assert plan.copied == ("images/a.png",)
        assert await _read(target, "images/a.png") == b"png"

        report = await copy_storage(source, target, compare_content=True)
        assert report.copied == ("images/a.png",)
        assert sorted(report.skipped) == ["docs/b.pdf", "empty"]
        assert await _read(target, "images/a.png") == b"PNG"

    async def test_an_object_stored_compressed_is_compared_decoded(
        self, tmp_path: Path
    ) -> None:
        source, fake = fake_s3_client()
        target = local_client(tmp_path)

        async def store_compressed(decoded: bytes) -> None:
            await source.put_object("app.js", decoded, content_type="text/javascript")
            stored = fake.buckets["uploads"]["app.js"]
            stored.size = 4
            stored.metadata["Content-Encoding"] = "gzip"

        await store_compressed(b"first version")
        assert (await copy_storage(source, target)).copied == ("app.js",)
        assert await _read(target, "app.js") == b"first version"
        assert (await copy_storage(source, target)).skipped == ("app.js",)
        await store_compressed(b"later version")
        assert (await copy_storage(source, target)).copied == ("app.js",)
        assert await _read(target, "app.js") == b"later version"


async def test_the_registered_error_class_is_raised(
    pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    class WebIntegrityError(StorageIntegrityError):
        pass

    source, target = pair
    await source.put_object("a", b"right")

    async def missing(key: str, *, bucket: str | None = None) -> AsyncIterator[bytes]:
        async def parts() -> AsyncIterator[bytes]:
            yield b"righ"

        return parts()

    monkeypatch.setattr(target, "stream_object", missing)
    register_error_class(StorageIntegrityError, WebIntegrityError)
    with pytest.raises(WebIntegrityError):
        await copy_storage(source, target)


async def test_folder_markers_are_left_behind(tmp_path: Path) -> None:
    source, _ = fake_s3_client()
    await source.put_object("folder/", b"")
    await source.put_object("folder/a", b"1")
    report = await copy_storage(source, local_client(tmp_path))
    assert (report.copied, report.skipped) == (("folder/a",), ())


async def test_a_key_the_local_client_refuses_stops_the_copy(tmp_path: Path) -> None:
    source, _ = fake_s3_client()
    await source.put_object("../escape", b"1")
    with pytest.raises(ValueError, match="key"):
        await copy_storage(source, local_client(tmp_path / "store"))
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


class TestRender:
    def test_a_real_run(self) -> None:
        report = StorageCopyReport(("a", "b"), ("c",), 10, dry_run=False)
        assert report.render() == (
            "copied 2 object(s), 10 byte(s); skipped 1 already at the target\n  a\n  b"
        )

    def test_a_dry_run_with_many_keys(self) -> None:
        keys = tuple(f"k{index:02d}" for index in range(23))
        lines = StorageCopyReport(keys, (), 0, dry_run=True).render().splitlines()
        assert lines[0].startswith("would copy 23 object(s)")
        assert lines[1:21] == [f"  k{index:02d}" for index in range(20)]
        assert lines[21:] == ["  ... and 3 more"]


class TestDirectoryObjectSource:
    @pytest.fixture
    def folder(self, tmp_path: Path) -> Path:
        root = tmp_path / "static"
        (root / "images").mkdir(parents=True)
        (root / "images" / "a.png").write_bytes(b"png")
        (root / "b.webp").write_bytes(b"0123456789")
        (tmp_path / "secret").write_bytes(b"secret")
        (root / "link").symlink_to(tmp_path / "secret")
        return root

    async def test_copies_a_plain_folder(self, folder: Path) -> None:
        target, _ = fake_s3_client()
        report = await copy_storage(
            DirectoryObjectSource(folder), target, target_bucket="images"
        )
        assert report.copied == ("b.webp", "images/a.png")
        stat = await target.stat_object("images/a.png", bucket="images")
        assert stat.content_type == "image/png"
        again = await copy_storage(
            DirectoryObjectSource(folder), target, target_bucket="images"
        )
        assert (again.copied, again.skipped) == ((), report.copied)

    async def test_lists_one_level_like_the_local_client(
        self, folder: Path, tmp_path: Path
    ) -> None:
        source = DirectoryObjectSource(folder)
        store: LocalObjectStorageClient = local_client(tmp_path / "store")
        await copy_storage(source, store)
        for prefix in ("", "images", "images/", "b", "nope"):
            for recursive in (True, False):
                assert await source.list_objects(
                    prefix, recursive=recursive
                ) == await store.list_objects(prefix, recursive=recursive)

    async def test_reads_a_range(self, folder: Path) -> None:
        source = DirectoryObjectSource(folder)
        stream = await source.stream_object("b.webp", offset=2, length=5, chunk_size=2)
        assert [part async for part in stream] == [b"23", b"45", b"6"]

    async def test_never_leaves_the_folder(self, folder: Path) -> None:
        source = DirectoryObjectSource(folder)
        assert "link" not in await source.list_objects()
        for key in ("../secret", "link", "/etc/passwd", "."):
            with pytest.raises(ValueError, match="escapes"):
                await source.stat_object(key)
            with pytest.raises(ValueError, match="escapes"):
                await source.stream_object(key)

    async def test_missing_file_bucket_and_folder(self, folder: Path) -> None:
        source = DirectoryObjectSource(folder)
        with pytest.raises(FileNotFoundError):
            await source.stat_object("images/nope.png")
        with pytest.raises(FileNotFoundError):
            await source.stat_object("images")
        with pytest.raises(ValueError, match="no buckets"):
            await source.list_objects(bucket="images")
        with pytest.raises(NotADirectoryError):
            DirectoryObjectSource(folder / "images" / "a.png")
