---
description: "Framework-free object storage: AsyncS3Client and BucketRoutedS3Client ([s3] extra), LocalObjectStorageClient with encryption ([storage-encryption] extra), and tus 1.0.0."
---

# Storage

`tempest_common.storage` gathers the object-storage primitives that do not
depend on FastAPI, Starlette, or SQLAlchemy:

- `AsyncS3Client` and `BucketRoutedS3Client` over `minio` (lazily imported
  in the `[s3]` extra);
- `LocalObjectStorageClient` for local disk, with atomic writes and URLs
  signed via `sign_path`;
- `LocalObjectCipher` and AES-256-GCM format constants (lazily importing
  `cryptography` in the `[storage-encryption]` extra);
- `SubjectObjectStorage`, which puts every file of a data subject under one
  prefix, to export and erase;
- `file_digest`, `object_digest` and `read_file_digest`, the chunked SHA-256;
- `UploadStorage`, the protocol of an upload's destination, with
  `LocalUploadStorage` (a directory), `S3UploadStorage` (a bucket) and
  `ObjectUploadStorage` (any client);
- `ObjectStorageClient`, the protocol the local and the S3 clients satisfy, with
  `copy_storage` and `StoredPathLayout` on top of it;
- `PresignedPost`, `POST_FILE_FIELD`, and the `DownloadableStore`,
  `BucketCredentialLike`, and `TusObjectClient` protocols;
- `tempest_common.storage.tus` with `TusUpload`, `TusStore`,
  `LocalTusStore`, and `S3TusStore`;
- framework-free error classes in `tempest_common.storage.errors`, always
  built through [`make_error`](errors.md).

HTTP responses and routers (`download_response`, `accel_redirect_response`,
`serve_object`, `object_download_response`, `verify_link`,
`signature_dependency`, `make_local_storage_router`, and `make_tus_router`)
stay in `tempest-fastapi-sdk`.

## Install

```bash
uv add tempest-common                          # local disk and tus
uv add "tempest-common[s3]"                    # + minio (AsyncS3Client)
uv add "tempest-common[storage-encryption]"    # + cryptography (local encryption)
```

## Complete example: local disk and tus metadata

```python
import asyncio
import tempfile
from pathlib import Path

from tempest_common.storage import LocalObjectStorageClient, ObjectStat
from tempest_common.storage.tus import (
    TusUpload,
    encode_upload_metadata,
    parse_upload_metadata,
)


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client = LocalObjectStorageClient(
            Path(tmp),
            public_url="https://api.example.com",
            signing_secret="example-secret",
            default_bucket="media",
        )
        etag: str = await client.put_object(
            "docs/hello.txt",
            b"hello world",
            content_type="text/plain",
        )
        stat: ObjectStat = await client.stat_object("docs/hello.txt")
        print(stat.size, stat.etag == etag)  # 11 True
        keys: list[str] = await client.list_objects("docs/")
        print(keys)  # ['docs/hello.txt']

    header: str = encode_upload_metadata({"filename": "nota.txt"})
    parsed: dict[str, str] = parse_upload_metadata(header)
    upload = TusUpload(id="u" * 32, length=11, offset=11, metadata=parsed)
    print(upload.completed, upload.filename)  # True nota.txt


asyncio.run(main())
```

## One type for disk and S3: `ObjectStorageClient`

The service uses the disk on a laptop and S3 in production.
`ObjectStorageClient` is the protocol `LocalObjectStorageClient`,
`AsyncS3Client` and `BucketRoutedS3Client` satisfy, so a function annotates one
type and serves all three:

```python
import asyncio
import tempfile

from tempest_common.storage import LocalObjectStorageClient, ObjectStorageClient


async def save_report(client: ObjectStorageClient, body: bytes) -> bool:
    created: bool = await client.ensure_bucket("reports")
    await client.put_object("2026/12.pdf", body, bucket="reports")
    return created


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client = LocalObjectStorageClient(
            tmp, public_url="https://api.example.com", signing_secret="example-secret"
        )
        print(await save_report(client, b"%PDF"))  # True
        print(await save_report(client, b"%PDF"))  # False


asyncio.run(main())
```

The protocol has `bucket_exists`, `ensure_bucket`, `put_object`,
`write_stream`, `stat_object`, `stream_object`, `list_objects`,
`remove_object`, `remove_objects`, `presigned_get_url`, `presigned_put_url` and
`presigned_post_policy`. A missing object is a `FileNotFoundError` in both.

!!! tip "Call `ensure_bucket` on disk too"
    On disk, the first `put_object` already creates the bucket's folder. On S3,
    writing to a bucket that does not exist fails. With `ensure_bucket` at the
    start, the code behaves the same in both.

`ensure_bucket` takes several processes at once, such as the workers of a service
booting together: one of them creates the bucket and answers `True`, the others
answer `False`.

For a function that only reads, annotate `ReadableObjectStore`
(`stat_object`, `stream_object` and `list_objects`). An `ObjectStorageClient`
value goes into it without conversion, and also where a signature asks for
`DownloadableStore`, `SubjectStorageClient` or `TusObjectClient`.

## Where an upload goes: `UploadStorage`

An upload has to go somewhere, and that place changes: a directory on the
laptop, a bucket in production. `UploadStorage` is the protocol of both:

```python
import asyncio
import tempfile
from collections.abc import AsyncIterator

from tempest_common.errors import PayloadTooLargeError
from tempest_common.media import InvalidFileTypeError, sniff_mime
from tempest_common.storage import LocalUploadStorage, UploadStorage


async def body(payload: bytes) -> AsyncIterator[bytes]:
    for start in range(0, len(payload), 4):
        yield payload[start : start + 4]


def is_png(first_chunk: bytes) -> bool:
    return sniff_mime(first_chunk) == "image/png"


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        storage: UploadStorage = LocalUploadStorage(tmp)
        result = await storage.write_stream("docs/a.txt", body(b"hello world"))
        print(result.key, result.size)  # docs/a.txt 11
        try:
            await storage.write_stream(
                "docs/b.txt", body(b"hello world"), max_size_bytes=5
            )
        except PayloadTooLargeError as error:
            print(error.status_code, await storage.exists("docs/b.txt"))  # 413 False
        try:
            await storage.write_stream("a.png", body(b"<html>"), validator=is_png)
        except InvalidFileTypeError as error:
            print(error.status_code, error.code)  # 415 INVALID_FILE_TYPE


asyncio.run(main())
```

- `write_stream` counts the bytes as they pass and hands the first chunk to
  `validator`; a refusal or an overflow leaves no file behind.
- `LocalUploadStorage` refuses a key that leaves the base directory and has no
  URL: `presigned_url` returns `None`.
- `S3UploadStorage(client, bucket=...)` writes to a bucket and returns a
  signed URL. It gathers the body in memory before sending; for a large file,
  use `ObjectUploadStorage`, right below, or `presigned_put_url`.

### In the storage the rest of the service uses: `ObjectUploadStorage`

`ObjectUploadStorage` writes through an `ObjectStorageClient`, so the upload
lands in the same storage as the rest of the service, with a bucket, a content
type, metadata and a signed link, on disk or on S3:

```python
import asyncio
import tempfile
from collections.abc import AsyncIterator

from tempest_common.storage import LocalObjectStorageClient, ObjectUploadStorage


async def body() -> AsyncIterator[bytes]:
    yield b"onnx "
    yield b"weights"


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client = LocalObjectStorageClient(
            tmp, public_url="https://api.example.com", signing_secret="example-secret"
        )
        storage = ObjectUploadStorage(client, bucket="models")
        result = await storage.write_stream(
            "yolo.onnx", body(), content_type="application/x-onnx"
        )
        stat = await client.stat_object("yolo.onnx", bucket="models")
        print(result.size, stat.content_type)  # 12 application/x-onnx


asyncio.run(main())
```

- The body goes through in chunks. On S3 it goes to a temporary file first (up
  to 1 MiB stays in memory), because S3 wants the size before the first byte.
- A refused first chunk or a payload over `max_size_bytes` stores nothing, and
  an object already under that key stays.
- `exists` answers `False` only for a missing object. An unreachable store or a
  refused credential raises.
- `result.path` is always `None`: on disk, the file may be encrypted. Read it
  through the client.

When the storage is built before the client exists (a router registered before
the lifespan), pass a function. It is called on every operation:

```py
storage = ObjectUploadStorage(lambda: app.state.storage, bucket="models")
```

## The path the database keeps: `StoredPathLayout`

The table keeps `/images/7.png` or `/documents/contract.pdf`. Declare once which
bucket each kind lives in and whether it is public:

```python
import asyncio
import tempfile
from datetime import timedelta

from tempest_common.storage import (
    LocalObjectStorageClient,
    StoredPathKind,
    StoredPathLayout,
)

KINDS: dict[str, StoredPathKind] = {
    "images": StoredPathKind(
        path_prefix="/images/",
        bucket="images",
        public_base_url="https://cdn.example.com/images",
    ),
    "documents": StoredPathKind(path_prefix="/documents/", bucket="private"),
}


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client = LocalObjectStorageClient(
            tmp, public_url="https://api.example.com", signing_secret="example-secret"
        )
        layout = StoredPathLayout(client, KINDS)
        print(await layout.ensure_buckets())  # ['images', 'private']

        photo: str = await layout.save("images", b"...", "image/png", name="7.png")
        print(photo)  # /images/7.png
        print(layout.public_url(photo))  # https://cdn.example.com/images/7.png

        contract: str = await layout.save("documents", b"%PDF", "application/pdf")
        print(contract.startswith("/documents/"))  # True
        print(layout.bucket_of(contract))  # private
        link: str = await layout.link(contract, timedelta(minutes=5))
        print(link.startswith("https://api.example.com/"))  # True

        rows: list[str] = [photo, contract, "/documents/lost.pdf"]
        print(await layout.find_missing(rows))  # ['/documents/lost.pdf']


asyncio.run(main())
```

- `ensure_buckets` creates the buckets that are missing and returns the ones it
  created. Call it when the service starts: `save` does not create a bucket, and
  S3 refuses a write to one that does not exist. Opening the bucket of a
  `public_base_url` to the public is still up to you.
- `public_url` only answers for a kind with a `public_base_url`; for a private
  one it raises `ValueError`. `link` signs a URL that expires.
- `save` without `name` generates a random name with the content type's
  extension.
- `find_missing` lists each bucket once, however many paths it gets.
- A column that also holds values from outside the layout, such as the photo of
  a login provider: `find_kind(path)` returns `None` instead of raising, and
  `find_missing(paths, skip_unmatched=True)` leaves that value out.
- A name that does not work as a key (`../a`, `a//b`, a backslash, a control
  character) is refused with `ValueError`, also when it comes URL-encoded
  (`%2e%2e%2fa`, `a%2fb`). `foto%20da%20mae.png` goes through. The same rule is
  in `check_object_key`.

Two kinds may share a bucket, each with its own `key_prefix`. A public and a
private one may not: the `public_base_url` reaches the whole bucket, and the
declaration is refused with `ValueError`.

## Moving from one storage to another: `copy_storage`

The database keeps the object's key, not its URL. Copying the objects and
switching the client is the whole migration, from disk to S3 or back:

```python
import asyncio
import tempfile
from pathlib import Path

from tempest_common.storage import (
    LocalObjectStorageClient,
    StorageCopyReport,
    copy_storage,
)


def open_store(folder: Path) -> LocalObjectStorageClient:
    return LocalObjectStorageClient(
        folder, public_url="https://api.example.com", signing_secret="example-secret"
    )


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        source = open_store(Path(tmp) / "old")
        target = open_store(Path(tmp) / "new")
        await source.put_object("a.txt", b"hello", content_type="text/plain")

        plan: StorageCopyReport = await copy_storage(source, target, dry_run=True)
        print(plan.copied, await target.list_objects())  # ('a.txt',) []

        report: StorageCopyReport = await copy_storage(source, target)
        print(report.copied, report.skipped)  # ('a.txt',) ()

        again: StorageCopyReport = await copy_storage(source, target)
        print(again.copied, again.skipped)  # () ('a.txt',)


asyncio.run(main())
```

- Each object is read back from the target and compared by SHA-256. If it
  differs, the bad copy is deleted and `StorageIntegrityError` comes out, with
  the key in `failed_keys`. If reading it back fails or is cancelled, the copy is
  deleted as well.
- Interrupted? Run it again: whatever is already at the target with the same
  size is skipped, without reading either side.
- The run stops at the first object it cannot copy, and the last line of the
  error says which one: `copy_storage stopped at 'docs/a.pdf'`.
- The content type and the metadata go along, and the source is only read.
- Objects go through in chunks, one at a time, never whole in memory.
- `print(report.render())` sums the run up in text.

One call copies one bucket; use `source_bucket` and `target_bucket` to choose.
For a plain folder, written without `LocalObjectStorageClient`, the source is
`DirectoryObjectSource`:

```py
await copy_storage(DirectoryObjectSource("static/images"), s3, target_bucket="images")
```

### Compare the content, not only the size

Use `compare_content=True` on the last run before you switch storage, and after a
run that died halfway. By size, two objects go unnoticed: the one that changed at
the source without changing size, and the one a killed process wrote to the
target and never got to check. With the option, both sides are read, and only an
object with the same SHA-256 is skipped:

```python
import asyncio
import tempfile
from pathlib import Path

from tempest_common.storage import LocalObjectStorageClient, copy_storage


def open_store(folder: Path) -> LocalObjectStorageClient:
    return LocalObjectStorageClient(
        folder, public_url="https://api.example.com", signing_secret="example-secret"
    )


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        source = open_store(Path(tmp) / "old")
        target = open_store(Path(tmp) / "new")
        await source.put_object("a.txt", b"hello")
        await copy_storage(source, target)

        await source.put_object("a.txt", b"HELLO")
        by_size = await copy_storage(source, target)
        print(by_size.copied)  # ()

        by_content = await copy_storage(source, target, compare_content=True)
        print(by_content.copied)  # ('a.txt',)

        audit = await copy_storage(source, target, dry_run=True, compare_content=True)
        print(audit.copied, audit.skipped)  # () ('a.txt',)


asyncio.run(main())
```

Together with `dry_run=True`, the call is an audit: `copied` lists what is
missing or different at the target, and nothing is written.

### What does not arrive the same

Read this before you migrate to or from S3:

- **S3 headers.** `Cache-Control`, `Content-Disposition` and `Content-Language`
  stay behind. An object stored with `Content-Encoding: gzip` arrives
  decompressed and without that header.
- **Metadata.** S3 gives the names back in lower case and refuses a value outside
  ASCII: a `filename` of `ação.pdf`, which the disk accepts, stops the copy with
  `ValueError`.
- **Keys.** S3 keeps `a` and `a/b` in the same bucket; on disk `a` would be a file
  and a folder, and the copy stops with `FileExistsError`. A key the local client
  refuses, such as `a//b`, stops it with `ValueError`.
- **Encrypted source.** Open the local client with its `encryption_keys`. Without
  them, what reaches the target is the ciphertext, with no error.
- **Disk space.** Going to S3, each object passes through a temporary file first:
  the temporary folder (`TMPDIR`) must have room for the largest one.

## Files per data subject: `SubjectObjectStorage`

Erasing a person's data includes their files. Finding "everything that
belongs to user 7" in a bucket only works when the key says so, and that is
why `SubjectObjectStorage` writes everything to `<prefix>/<subject>/<name>`:

```python
import asyncio
import tempfile

from tempest_common.storage import LocalObjectStorageClient, SubjectObjectStorage


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client = LocalObjectStorageClient(
            tmp, public_url="https://api.example.com", signing_secret="example-secret"
        )
        storage = SubjectObjectStorage(client, prefix="users")
        print(await storage.put(7, "docs/rg.pdf", b"%PDF-"))  # users/7/docs/rg.pdf
        await storage.put(77, "avatar.png", b"png")
        print(await storage.names(7))  # ['docs/rg.pdf']
        print(await storage.delete_all(7))  # 1
        print(await storage.names(77))  # ['avatar.png']


asyncio.run(main())
```

- The prefix ends in `/`: erasing subject `7` does not touch `77`.
- `delete_all` lists the prefix and deletes in batch. When the store refuses
  some key, it raises `SubjectErasureError` with the keys in `errors`; the
  others are already gone.
- `read(subject, name, max_bytes=limit + 1)` checks a direct upload without
  bringing the whole file: more than `limit` bytes back means it is too big.
- `presign`, `presign_put` and `presign_post` always sign under the subject's
  prefix. A name with `..` or a leading `/` is a `ValueError`.

## Digests: `read_file_digest`, `file_digest`, `object_digest`

All three return `(sha256, size)`, reading in 1 MiB chunks:

```python
import hashlib
import tempfile
from pathlib import Path

from tempest_common.storage import read_file_digest

with tempfile.TemporaryDirectory() as tmp:
    model = Path(tmp) / "model.onnx"
    model.write_bytes(b"weights")
    sha256, size = read_file_digest(model)
    print(sha256 == hashlib.sha256(b"weights").hexdigest(), size)  # True 7
```

- `read_file_digest` is synchronous and reads the file on every call. From
  async code, call it through `asyncio.to_thread`.
- `file_digest(path)` and `object_digest(client, bucket, key)` are async and
  keep the first result in the process. Use them only for **immutable**
  content: a file rewritten at the same path keeps answering the old digest.

## Framework-free errors

Modules always raise via `make_error`, keeping the SDK's `code` and HTTP
status semantics:

| Class | Base | HTTP | `code` |
| --- | --- | --- | --- |
| `StorageError` | `TempestError` | `502` | `STORAGE_ERROR` |
| `StorageUnavailableError` | `StorageError` | `503` | `STORAGE_UNAVAILABLE` |
| `StorageObjectNotFoundError` | `StorageError`, `NotFoundError`, `FileNotFoundError` | `404` | `STORAGE_OBJECT_NOT_FOUND` |
| `StorageIntegrityError` | `TempestError` | `500` | `STORAGE_INTEGRITY_ERROR` |
| `IntegrationDisabledError` | `TempestError` | `503` | `INTEGRATION_DISABLED` |
| `TusInvalidHeaderError` | `InvalidInputError` | `400` | `TUS_HEADER_INVALID` |

`write_stream` reuses `PayloadTooLargeError` (`413`, `FILE_TOO_LARGE`) from
`tempest_common.errors`, and the `write_stream` of an `UploadStorage` also
raises `InvalidFileTypeError` (`415`, `INVALID_FILE_TYPE`) from
[`tempest_common.media`](media.md).

## Migrating to encryption at rest

`encrypt_existing()` encrypts the objects already on disk when
`encryption_keys` was turned on. Their bytes are whatever the uploader sent,
so starting with the `TFSDKENC` magic proves nothing: an object counts as
encrypted only when its header is valid **and** its first block
authenticates under a key of the ring. A header that is not the format is
plaintext and gets encrypted. A well-formed header that does not verify (a
key id outside the ring, a forged block) is neither skipped nor encrypted
again — it may be a genuine object under a retired key.

One failing object does not stop the walk: `encrypt_existing()` and
`reencrypt()` handle every other object and then raise
`StorageIntegrityError` with `failed_keys`, the tuple of keys left behind.
The keys stay out of `details`, so they never reach an HTTP response built
from it.

## Recap

- Base install: local disk (`LocalObjectStorageClient`) and `tus`
  (`LocalTusStore`, `S3TusStore`).
- `[s3]` lazily loads `minio` for `AsyncS3Client` and
  `BucketRoutedS3Client`.
- `[storage-encryption]` lazily loads `cryptography` for `encryption_keys`.
- `ObjectStorageClient` is the type to annotate: it covers disk and S3.
- `ObjectUploadStorage` takes uploads, `StoredPathLayout` translates the paths in
  the database and `copy_storage` moves one storage to another.
- `BucketRoutedS3Client` accepts any credential matching
  `BucketCredentialLike`.
