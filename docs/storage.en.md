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
`tempest_common.errors`.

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
