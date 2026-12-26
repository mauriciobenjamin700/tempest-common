"""``StoredPathLayout`` over the local and the S3 client."""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

import pytest

from tempest_common.storage import (
    LocalObjectStorageClient,
    ObjectStorageClient,
    StorageError,
    StoredPathKind,
    StoredPathLayout,
    check_object_key,
)
from tests.storage._s3_fakes import fake_s3_client, local_client

KINDS: dict[str, StoredPathKind] = {
    "images": StoredPathKind(
        path_prefix="/images/",
        bucket="images",
        public_base_url="https://cdn.example.com/images/",
    ),
    "documents": StoredPathKind(path_prefix="/documents/", bucket="private"),
}


@pytest.fixture(params=["local", "s3"])
def client(request: pytest.FixtureRequest, tmp_path: Path) -> ObjectStorageClient:
    if request.param == "local":
        return local_client(tmp_path)
    return fake_s3_client()[0]


@pytest.fixture
def layout(client: ObjectStorageClient) -> StoredPathLayout:
    return StoredPathLayout(client, KINDS)


class TestReading:
    def test_bucket_and_key(self, layout: StoredPathLayout) -> None:
        assert layout.bucket_of("/images/a.png") == "images"
        assert layout.key_of("/images/a.png") == "a.png"
        assert layout.bucket_of("/documents/2026/rg.pdf") == "private"
        assert layout.key_of("/documents/2026/rg.pdf") == "2026/rg.pdf"
        assert layout.kind_of("/images/a.png").public is True
        assert layout.kind_of("/documents/a").public is False

    @pytest.mark.parametrize(
        "path", ["", "a.png", "images/a.png", "/image/a.png", "/images", "/videos/a"]
    )
    def test_an_unknown_path_is_refused(
        self, layout: StoredPathLayout, path: str
    ) -> None:
        for call in (layout.bucket_of, layout.key_of, layout.public_url):
            with pytest.raises(ValueError, match="no declared kind"):
                call(path)

    def test_find_kind_returns_none_for_what_is_not_ours(
        self, layout: StoredPathLayout
    ) -> None:
        assert layout.find_kind("/images/a.png") == KINDS["images"]
        assert layout.find_kind("https://cdn.example.com/a.png") is None

    async def test_find_missing_may_skip_what_is_not_ours(
        self, layout: StoredPathLayout, client: ObjectStorageClient
    ) -> None:
        await layout.ensure_buckets()
        kept = await layout.save("images", b"x", "image/png")
        paths = [kept, "https://x/y.png", "/images/gone.png"]

        assert await layout.find_missing(paths, skip_unmatched=True) == [
            "/images/gone.png"
        ]
        assert await layout.find_missing(["https://x/y"], skip_unmatched=True) == []
        with pytest.raises(ValueError, match="no declared kind"):
            await layout.find_missing(paths)
        with pytest.raises(ValueError, match="unsafe object key"):
            await layout.find_missing(["/images/../a"], skip_unmatched=True)

    @pytest.mark.parametrize(
        "path",
        [
            "/images/",
            "/images/../private/a",
            "/images//a",
            "/images/a/",
            "/images/a\\b",
            "/images/a\x00",
            "/images/%2e%2e%2fprivate%2fa",
            "/images/%252e%252e/a",
        ],
    )
    async def test_an_unsafe_path_is_refused(
        self, layout: StoredPathLayout, path: str
    ) -> None:
        with pytest.raises(ValueError, match="unsafe object key"):
            layout.key_of(path)
        with pytest.raises(ValueError, match="unsafe object key"):
            layout.public_url(path)
        with pytest.raises(ValueError, match="unsafe object key"):
            await layout.link(path)
        with pytest.raises(ValueError, match="unsafe object key"):
            await layout.find_missing([path])

    def test_public_url_is_encoded(self, layout: StoredPathLayout) -> None:
        assert (
            layout.public_url("/images/2026/foto da mãe?#.png")
            == "https://cdn.example.com/images/2026/foto%20da%20m%C3%A3e%3F%23.png"
        )

    def test_a_private_path_has_no_public_url(self, layout: StoredPathLayout) -> None:
        with pytest.raises(ValueError, match="private"):
            layout.public_url("/documents/rg.pdf")

    async def test_link_is_signed_for_the_right_object(self) -> None:
        client, _ = fake_s3_client()
        layout = StoredPathLayout(client, KINDS)
        assert (
            await layout.link("/documents/rg.pdf", timedelta(minutes=5))
            == "https://fake.minio/private/rg.pdf?op=GET&exp=300"
        )


class TestSave:
    async def test_returns_the_path_to_store(
        self, layout: StoredPathLayout, client: ObjectStorageClient
    ) -> None:
        path = await layout.save("documents", b"%PDF", "application/pdf")
        assert re.fullmatch(r"/documents/[0-9a-f]{32}\.pdf", path)
        stat = await client.stat_object(layout.key_of(path), bucket="private")
        assert (stat.size, stat.content_type) == (4, "application/pdf")
        assert await layout.find_missing([path]) == []
        assert await layout.save("documents", b"%PDF", "application/pdf") != path

    @pytest.mark.parametrize(
        ("content_type", "extension"),
        [
            ("image/jpeg", ".jpg"),
            ("image/webp", ".webp"),
            ("Text/Plain; charset=utf-8", ".txt"),
            (
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ".xlsx",
            ),
            ("application/x-unknown", ""),
        ],
    )
    async def test_the_extension_follows_the_type(
        self, layout: StoredPathLayout, content_type: str, extension: str
    ) -> None:
        path = await layout.save("images", b"x", content_type)
        assert re.fullmatch(rf"/images/[0-9a-f]{{32}}{re.escape(extension)}", path)

    async def test_a_chosen_name(
        self, layout: StoredPathLayout, client: ObjectStorageClient
    ) -> None:
        path = await layout.save("images", b"x", "image/png", name="users/7.png")
        assert path == layout.path_for("images", "users/7.png") == "/images/users/7.png"
        assert await client.list_objects(bucket="images") == ["users/7.png"]

    async def test_refuses_an_unsafe_name_or_an_unknown_kind(
        self, layout: StoredPathLayout, client: ObjectStorageClient
    ) -> None:
        for name in ("", "../a", "/a", "a/../../b", "..%2fa", "https://a/b"):
            with pytest.raises(ValueError, match="unsafe object key"):
                await layout.save("images", b"x", "image/png", name=name)
        with pytest.raises(ValueError, match="unknown kind 'videos'"):
            await layout.save("videos", b"x", "video/mp4")
        assert await client.bucket_exists("images") is False


class TestEnsureBuckets:
    async def test_creates_each_bucket_once(
        self, client: ObjectStorageClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[str | None] = []
        ensure_bucket = client.ensure_bucket

        async def counting(bucket: str | None = None) -> bool:
            asked.append(bucket)
            return await ensure_bucket(bucket)

        monkeypatch.setattr(client, "ensure_bucket", counting)
        shared = StoredPathKind(path_prefix="/rg/", bucket="private", key_prefix="rg/")
        cnh = StoredPathKind(path_prefix="/cnh/", bucket="private", key_prefix="cnh/")
        layout = StoredPathLayout(
            client, {"images": KINDS["images"], "rg": shared, "cnh": cnh}
        )
        await client.put_object("rg/old.png", b"x", bucket="private")
        assert await layout.ensure_buckets() == ["images"]
        assert await layout.ensure_buckets() == []
        assert asked == ["images", "private"] * 2


class TestFindMissing:
    async def test_lists_each_bucket_once(
        self,
        layout: StoredPathLayout,
        client: ObjectStorageClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        listed: list[str | None] = []
        list_objects = client.list_objects

        async def counting(
            prefix: str = "", *, bucket: str | None = None, recursive: bool = True
        ) -> list[str]:
            listed.append(bucket)
            return await list_objects(prefix, bucket=bucket, recursive=recursive)

        async def forbidden(key: str, *, bucket: str | None = None) -> None:
            pytest.fail("find_missing asked for one object")

        kept = [
            await layout.save(kind, b"x", "image/png", name=f"{index}.png")
            for kind in KINDS
            for index in range(20)
        ]
        monkeypatch.setattr(client, "list_objects", counting)
        monkeypatch.setattr(client, "stat_object", forbidden)
        gone = ["/documents/gone.pdf", "/images/gone.png"]
        assert await layout.find_missing([gone[0], *kept, gone[1], gone[0]]) == gone
        assert sorted(listed, key=str) == ["images", "private"]

    async def test_a_bucket_that_does_not_exist(self, tmp_path: Path) -> None:
        """The store answers: S3 refuses the listing, the disk lists nothing."""
        paths = ["/documents/a.pdf"]
        on_disk = StoredPathLayout(local_client(tmp_path), KINDS)
        assert await on_disk.find_missing(paths) == paths
        on_s3 = StoredPathLayout(fake_s3_client()[0], KINDS)
        with pytest.raises(StorageError) as caught:
            await on_s3.find_missing(paths)
        assert caught.value.s3_code == "NoSuchBucket"
        await on_s3.ensure_buckets()
        assert await on_s3.find_missing(paths) == paths

    async def test_only_the_buckets_involved(self, layout: StoredPathLayout) -> None:
        assert await layout.find_missing([]) == []

    async def test_kinds_sharing_a_bucket(self, client: ObjectStorageClient) -> None:
        layout = StoredPathLayout(
            client,
            {
                "rg": StoredPathKind(path_prefix="/rg/", bucket="b", key_prefix="rg/"),
                "cnh": StoredPathKind(
                    path_prefix="/cnh/", bucket="b", key_prefix="cnh/"
                ),
            },
        )
        path = await layout.save("rg", b"x", "image/png", name="1.png")
        assert layout.key_of(path) == "rg/1.png"
        assert await layout.find_missing([path, "/cnh/1.png"]) == ["/cnh/1.png"]


class TestDeclaration:
    @pytest.mark.parametrize(
        "path_prefix", ["", "/", "//", "images", "/images", "images/", "/../", "/a//b/"]
    )
    def test_a_bad_path_prefix(self, path_prefix: str) -> None:
        with pytest.raises(ValueError, match=r"path_prefix|unsafe"):
            StoredPathKind(path_prefix=path_prefix, bucket="b")

    def test_a_bad_bucket_key_prefix_or_url(self) -> None:
        with pytest.raises(ValueError, match="bucket"):
            StoredPathKind(path_prefix="/a/", bucket="")
        with pytest.raises(ValueError, match="key_prefix"):
            StoredPathKind(path_prefix="/a/", bucket="b", key_prefix="a")
        with pytest.raises(ValueError, match="unsafe"):
            StoredPathKind(path_prefix="/a/", bucket="b", key_prefix="../")
        with pytest.raises(ValueError, match="public_base_url"):
            StoredPathKind(path_prefix="/a/", bucket="b", public_base_url="")

    def test_no_kinds(self, client: ObjectStorageClient) -> None:
        with pytest.raises(ValueError, match="at least one"):
            StoredPathLayout(client, {})

    def test_overlapping_paths(self, client: ObjectStorageClient) -> None:
        with pytest.raises(ValueError, match="overlap"):
            StoredPathLayout(
                client,
                {
                    "all": StoredPathKind(path_prefix="/files/", bucket="a"),
                    "rg": StoredPathKind(path_prefix="/files/rg/", bucket="b"),
                },
            )

    def test_overlapping_keys(self, client: ObjectStorageClient) -> None:
        with pytest.raises(ValueError, match="key_prefix"):
            StoredPathLayout(
                client,
                {
                    "a": StoredPathKind(path_prefix="/a/", bucket="b"),
                    "c": StoredPathKind(path_prefix="/c/", bucket="b", key_prefix="c/"),
                },
            )

    def test_public_and_private_never_share_a_bucket(
        self, client: ObjectStorageClient
    ) -> None:
        with pytest.raises(ValueError, match="only one is public"):
            StoredPathLayout(
                client,
                {
                    "a": StoredPathKind(
                        path_prefix="/a/",
                        bucket="b",
                        key_prefix="a/",
                        public_base_url="https://cdn.example.com",
                    ),
                    "c": StoredPathKind(path_prefix="/c/", bucket="b", key_prefix="c/"),
                },
            )

    async def test_a_callable_client(self, tmp_path: Path) -> None:
        built: list[LocalObjectStorageClient] = []
        layout = StoredPathLayout(lambda: built[0], KINDS)
        assert layout.bucket_of("/images/a") == "images"
        built.append(local_client(tmp_path))
        path = await layout.save("images", b"x", "image/png")
        assert await built[0].list_objects(bucket="images") == [layout.key_of(path)]


class TestCheckObjectKey:
    @pytest.mark.parametrize(
        "key",
        [
            *("a", "a/b.png", "ação.png", "..a", "a b", "a" * 245),
            *("foto%20da%20mae.png", "100%.png", "50%de.png", "v1%2e2.txt", "%"),
            "/".join("a" * 512),
        ],
    )
    async def test_accepted_keys_work_on_both_clients(
        self, key: str, client: ObjectStorageClient
    ) -> None:
        assert check_object_key(key) == key
        await client.put_object(key, b"x")
        assert await client.list_objects() == [key]

    @pytest.mark.parametrize(
        "key",
        [
            *("", ".", "..", "/", "/a", "a/", "a//b", "a/../b", "a\\b"),
            *("a\x00", "a\nb", "a\x7f", "a.meta.json", "a" * 246, "\ud800"),
            "/".join("a" * 513),
        ],
    )
    def test_refused_keys(self, key: str) -> None:
        with pytest.raises(ValueError, match=r"unsafe object key|surrogates"):
            check_object_key(key)

    @pytest.mark.parametrize(
        "key",
        [
            *("%2e", "%2E%2e", "%2e%2e%2fsecret", "%2e%2e/secret", "a/.%2e/b"),
            *("a%2fb", "a%2Fb", "a%5cb", "a%5Cb", "https%3A%2F%2Fevil"),
            *("a%00b", "a%0d%0ab", "a%7f", "a%2emeta.json"),
            *("%252e%252e%252fx", "a%25252fb", "%" + "25" * 118 + "2f"),
        ],
    )
    def test_a_name_that_decodes_into_an_unsafe_one_is_refused(self, key: str) -> None:
        with pytest.raises(ValueError, match="unsafe object key"):
            check_object_key(key)
