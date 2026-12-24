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
- `UploadStorage`, the protocol of an upload's destination, with
  `LocalUploadStorage` (a directory) and `S3UploadStorage` (a bucket);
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
  prefer `presigned_put_url`.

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
- `BucketRoutedS3Client` accepts any credential matching
  `BucketCredentialLike`.
