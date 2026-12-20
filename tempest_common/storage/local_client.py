"""Object storage on the local filesystem, with signed links to app routes.

:class:`LocalObjectStorageClient` stores objects in a local directory tree
(``objects/``, ``meta/``, ``tmp/``), writes atomically via
:func:`os.replace`, optionally encrypts at rest with AES-256-GCM
(:mod:`tempest_common.storage.local_crypto`), and mints signed URLs using
:func:`tempest_common.security.sign_path`.

The FastAPI/Starlette pieces (``download_response``, ``verify_link``,
``signature_dependency`` and ``make_local_storage_router``) stay in
``tempest-fastapi-sdk``.
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from collections.abc import AsyncIterator, Mapping
from pathlib import Path
from typing import IO, BinaryIO

from tempest_common.errors import PayloadTooLargeError, make_error
from tempest_common.storage._local_base import (
    _META_DIR,
    _OBJECTS_DIR,
    _TMP_DIR,
    _ObjectMeta,
    _ObjectWriter,
    _segment_ok,
)
from tempest_common.storage._local_base import (
    DEFAULT_LOCAL_MAX_UPLOAD_BYTES as DEFAULT_LOCAL_MAX_UPLOAD_BYTES,
)
from tempest_common.storage._local_base import (
    DEFAULT_LOCAL_STORAGE_ROUTE_PREFIX as DEFAULT_LOCAL_STORAGE_ROUTE_PREFIX,
)
from tempest_common.storage._local_base import (
    LOCAL_GET_LINK_PARAMS as LOCAL_GET_LINK_PARAMS,
)
from tempest_common.storage._local_base import (
    LOCAL_META_SUFFIX as LOCAL_META_SUFFIX,
)
from tempest_common.storage._local_base import (
    LOCAL_POST_LINK_PARAMS as LOCAL_POST_LINK_PARAMS,
)
from tempest_common.storage._local_base import (
    LOCAL_PRESIGN_MAX_EXPIRES as LOCAL_PRESIGN_MAX_EXPIRES,
)
from tempest_common.storage._local_base import (
    LOCAL_STORAGE_CHUNK_SIZE as LOCAL_STORAGE_CHUNK_SIZE,
)
from tempest_common.storage._local_base import (
    LOCAL_STORAGE_GET_PURPOSE as LOCAL_STORAGE_GET_PURPOSE,
)
from tempest_common.storage._local_base import (
    LOCAL_STORAGE_POST_PURPOSE as LOCAL_STORAGE_POST_PURPOSE,
)
from tempest_common.storage._local_base import (
    LOCAL_STORAGE_PUT_PURPOSE as LOCAL_STORAGE_PUT_PURPOSE,
)
from tempest_common.storage._local_base import (
    LocalObjectNotFoundError as LocalObjectNotFoundError,
)
from tempest_common.storage._local_base import (
    bound_purpose as bound_purpose,
)
from tempest_common.storage._local_links import _LocalLinksMixin
from tempest_common.storage._local_maintenance import _LocalMaintenanceMixin
from tempest_common.storage._local_read import _LocalReadMixin
from tempest_common.storage.errors import IntegrationDisabledError
from tempest_common.storage.local_crypto import (
    LocalObjectCipher,
    check_encryption_keys,
)


class LocalObjectStorageClient(
    _LocalLinksMixin, _LocalReadMixin, _LocalMaintenanceMixin
):
    """Object storage in a local directory, with signed links to the app.

    Attributes:
        base_dir (Path): Resolved root of the store.
        public_url (str): Scheme and host links start with, no trailing slash.
        route_prefix (str): Path the signed routes live under.
        default_bucket (str): Bucket used when a call passes none.
        max_upload_bytes (int): Largest body signed uploads accept.
        enabled (bool): ``False`` makes every operation raise
            :class:`~tempest_common.storage.IntegrationDisabledError`.
        allow_plaintext_read (bool): Whether plaintext objects are served
            while encryption is enabled.
    """

    def __init__(
        self,
        base_dir: Path | str,
        *,
        public_url: str,
        signing_secret: str,
        default_bucket: str = "uploads",
        route_prefix: str = DEFAULT_LOCAL_STORAGE_ROUTE_PREFIX,
        max_upload_bytes: int = DEFAULT_LOCAL_MAX_UPLOAD_BYTES,
        enabled: bool = True,
        encryption_keys: Mapping[str, bytes] | None = None,
        allow_plaintext_read: bool = False,
    ) -> None:
        """Create the store's directories and keep the signing material.

        Args:
            base_dir (Path | str): Root directory of the store.
            public_url (str): Scheme and host where the app is reached.
            signing_secret (str): Secret used to sign URLs.
            default_bucket (str): Default bucket name.
            route_prefix (str): Sub-path where signed routes are mounted.
            max_upload_bytes (int): Maximum body size for signed uploads.
            enabled (bool): ``False`` skips creating directories and raises
                :class:`IntegrationDisabledError` on every operation.
            encryption_keys (Mapping[str, bytes] | None): Optional AES-256
                key ring for encryption at rest.
            allow_plaintext_read (bool): Whether plaintext objects may be
                read when ``encryption_keys`` is set.

        Raises:
            ValueError: When arguments are invalid.
            ImportError: When ``encryption_keys`` is set on an enabled
                client and ``cryptography`` is not installed.
        """
        cleaned_url = public_url.rstrip("/")
        if not cleaned_url.startswith(("http://", "https://")):
            raise ValueError(
                f"public_url must start with http:// or https://, got {public_url!r}"
            )
        cleaned_prefix = route_prefix.rstrip("/")
        if not route_prefix.startswith("/"):
            raise ValueError(f"route_prefix must start with '/', got {route_prefix!r}")
        if not cleaned_prefix:
            raise ValueError(
                f"route_prefix cannot be the root path, got {route_prefix!r}: "
                "mount the signed routes under a sub-path such as '/storage'"
            )
        if max_upload_bytes < 1:
            raise ValueError("max_upload_bytes must be at least 1")
        self._check_bucket(default_bucket)
        self.base_dir: Path = Path(base_dir).resolve()
        self.public_url: str = cleaned_url
        self.route_prefix: str = cleaned_prefix
        self.default_bucket: str = default_bucket
        self.max_upload_bytes: int = max_upload_bytes
        self.enabled: bool = enabled
        self.allow_plaintext_read: bool = allow_plaintext_read
        self._secret: str = signing_secret
        keys = check_encryption_keys(encryption_keys or {})
        self._cipher: LocalObjectCipher | None = None
        if not enabled:
            return
        if not signing_secret:
            raise ValueError("signing_secret must be a non-empty string")
        if keys:
            self._cipher = LocalObjectCipher(keys)
        for name in (_OBJECTS_DIR, _META_DIR, _TMP_DIR):
            (self.base_dir / name).mkdir(parents=True, exist_ok=True)

    @property
    def encrypted(self) -> bool:
        """Whether objects are written encrypted at rest.

        Returns:
            bool: ``True`` when the client holds ``encryption_keys``.
        """
        return self._cipher is not None

    @property
    def write_key_id(self) -> str | None:
        """Id of the key new objects are sealed with.

        Returns:
            str | None: First id of ``encryption_keys``, or ``None``.
        """
        return self._cipher.write_key_id if self._cipher is not None else None

    def _object_name(self, key: str, bucket: str | None) -> str:
        """Name an object as its encrypted blocks are bound to it.

        Args:
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            str: ``<bucket>/<key>``.
        """
        return f"{self._bucket(bucket)}/{key}"

    def _writer(self, out: IO[bytes], key: str, bucket: str | None) -> _ObjectWriter:
        """Wrap a temporary file in the writer this store needs.

        Args:
            out (IO[bytes]): Open temporary file.
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            _ObjectWriter: Sealing writer when encrypted, plain otherwise.
        """
        encryptor = (
            self._cipher.encryptor(self._object_name(key, bucket))
            if self._cipher is not None
            else None
        )
        return _ObjectWriter(out, encryptor)

    def _check_enabled(self) -> None:
        """Refuse the call when the integration is switched off.

        Raises:
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        if not self.enabled:
            raise make_error(
                IntegrationDisabledError,
                "The storage integration is disabled in this environment",
                details={"integration": "storage"},
            )

    @staticmethod
    def _check_bucket(bucket: str) -> str:
        """Validate a bucket name.

        Args:
            bucket (str): Candidate bucket name.

        Returns:
            str: ``bucket`` unchanged.

        Raises:
            ValueError: When invalid.
        """
        if "/" in bucket or bucket.startswith(".") or not _segment_ok(bucket):
            raise ValueError(f"invalid bucket name {bucket!r}")
        return bucket

    @staticmethod
    def check_key(key: str) -> str:
        """Validate an object key.

        Args:
            key (str): Candidate key, ``/``-separated.

        Returns:
            str: ``key`` unchanged.

        Raises:
            ValueError: When invalid or escaping the bucket.
        """
        if (
            not key
            or key.startswith("/")
            or not all(_segment_ok(part) for part in key.split("/"))
        ):
            raise ValueError(f"invalid object key {key!r}")
        return key

    def _bucket(self, bucket: str | None) -> str:
        """Resolve and validate the bucket of a call.

        Args:
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            str: Validated bucket name.
        """
        return self._check_bucket(bucket or self.default_bucket)

    def _inside(self, root: Path, relative: str) -> Path:
        """Join ``relative`` under ``root`` and refuse anything that escapes.

        Args:
            root (Path): Tree root (``objects/`` or ``meta/``).
            relative (str): Validated ``<bucket>/<key>`` path.

        Returns:
            Path: Resolved path inside ``root``.

        Raises:
            ValueError: When the resolved path escapes ``root``.
        """
        resolved_root = root.resolve()
        candidate = (resolved_root / relative).resolve()
        if resolved_root not in candidate.parents:
            raise ValueError(f"object path escapes the store: {relative!r}")
        return candidate

    def object_path(self, key: str, *, bucket: str | None = None) -> Path:
        """Return where the bytes of ``key`` live on disk.

        Args:
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            Path: File path (it may not exist).

        Raises:
            ValueError: When the bucket or key is invalid.
        """
        target = self._bucket(bucket)
        return self._inside(
            self.base_dir / _OBJECTS_DIR, f"{target}/{self.check_key(key)}"
        )

    def _meta_path(self, key: str, bucket: str | None) -> Path:
        """Return where the metadata of ``key`` lives on disk.

        Args:
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            Path: Metadata file path.
        """
        target = self._bucket(bucket)
        return self._inside(
            self.base_dir / _META_DIR,
            f"{target}/{self.check_key(key)}{LOCAL_META_SUFFIX}",
        )

    def _temp_file(self) -> tuple[IO[bytes], Path]:
        """Open a fresh temporary file on the store's filesystem.

        Returns:
            tuple[IO[bytes], Path]: Open binary handle and its path.
        """
        handle, name = tempfile.mkstemp(dir=self.base_dir / _TMP_DIR)
        return os.fdopen(handle, "wb"), Path(name)

    def _commit(
        self,
        temp: Path,
        *,
        key: str,
        bucket: str | None,
        meta: _ObjectMeta,
    ) -> None:
        """Move a finished temporary file into place and write metadata.

        Args:
            temp (Path): Temporary file holding the full payload.
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.
            meta (_ObjectMeta): Metadata to store beside the object.
        """
        target = self.object_path(key, bucket=bucket)
        meta_target = self._meta_path(key, bucket)
        target.parent.mkdir(parents=True, exist_ok=True)
        meta_target.parent.mkdir(parents=True, exist_ok=True)
        handle, meta_temp_name = tempfile.mkstemp(dir=self.base_dir / _TMP_DIR)
        meta_temp = Path(meta_temp_name)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump(
                    {
                        "content_type": meta.content_type,
                        "metadata": meta.metadata,
                        "etag": meta.etag,
                    },
                    out,
                )
            os.replace(temp, target)
            os.replace(meta_temp, meta_target)
        finally:
            temp.unlink(missing_ok=True)
            meta_temp.unlink(missing_ok=True)

    def _put_sync(
        self,
        key: str,
        data: bytes | BinaryIO,
        *,
        bucket: str | None,
        content_type: str,
        metadata: dict[str, str] | None,
        length: int | None,
    ) -> str:
        """Write a payload atomically; the blocking half of :meth:`put_object`.

        Args:
            key (str): Object key.
            data (bytes | BinaryIO): Payload.
            bucket (str | None): Bucket; ``None`` for the default.
            content_type (str): MIME type.
            metadata (dict[str, str] | None): User metadata.
            length (int | None): Bytes to read from a stream.

        Returns:
            str: ETag of the stored bytes.
        """
        self.object_path(key, bucket=bucket)
        out, temp = self._temp_file()
        try:
            writer = self._writer(out, key, bucket)
            try:
                if isinstance(data, bytes):
                    writer.write(data)
                else:
                    remaining = None if length is None or length < 0 else length
                    while remaining is None or remaining > 0:
                        size = LOCAL_STORAGE_CHUNK_SIZE
                        if remaining is not None:
                            size = min(size, remaining)
                        chunk = data.read(size)
                        if not chunk:
                            break
                        writer.write(chunk)
                        if remaining is not None:
                            remaining -= len(chunk)
                etag = writer.finish()
            finally:
                writer.close()
            self._commit(
                temp,
                key=key,
                bucket=bucket,
                meta=_ObjectMeta(content_type, dict(metadata or {}), etag),
            )
        finally:
            temp.unlink(missing_ok=True)
        return etag

    async def put_object(
        self,
        key: str,
        data: bytes | BinaryIO,
        *,
        bucket: str | None = None,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
        length: int | None = None,
    ) -> str:
        """Store one object, replacing any previous one atomically.

        Args:
            key (str): Object key.
            data (bytes | BinaryIO): Payload bytes or binary stream.
            bucket (str | None): Target bucket.
            content_type (str): MIME type.
            metadata (dict[str, str] | None): User metadata.
            length (int | None): Bytes to read from a stream.

        Returns:
            str: ETag (MD5 of stored bytes, hex).

        Raises:
            ValueError: When the bucket or key is invalid.
            OSError: When the write fails.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        return await asyncio.to_thread(
            self._put_sync,
            key,
            data,
            bucket=bucket,
            content_type=content_type,
            metadata=metadata,
            length=length,
        )

    async def write_stream(
        self,
        key: str,
        chunks: AsyncIterator[bytes],
        *,
        bucket: str | None = None,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
        max_bytes: int | None = None,
    ) -> str:
        """Store an object from an async chunk stream, capped at ``max_bytes``.

        Args:
            key (str): Object key.
            chunks (AsyncIterator[bytes]): Payload chunks in order.
            bucket (str | None): Target bucket.
            content_type (str): MIME type.
            metadata (dict[str, str] | None): User metadata.
            max_bytes (int | None): Maximum plaintext bytes accepted.

        Returns:
            str: ETag (MD5 of stored bytes, hex).

        Raises:
            PayloadTooLargeError: When the stream exceeds ``max_bytes``
                (``413`` ``FILE_TOO_LARGE``).
            ValueError: When the bucket or key is invalid.
            OSError: When the write fails.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        self.object_path(key, bucket=bucket)
        out, temp = await asyncio.to_thread(self._temp_file)
        total = 0
        try:
            writer = self._writer(out, key, bucket)
            try:
                async for chunk in chunks:
                    total += len(chunk)
                    if max_bytes is not None and total > max_bytes:
                        raise make_error(
                            PayloadTooLargeError,
                            details={"max_size_bytes": max_bytes},
                        )
                    await asyncio.to_thread(writer.write, chunk)
                etag = await asyncio.to_thread(writer.finish)
            finally:
                await asyncio.to_thread(writer.close)
            await asyncio.to_thread(
                self._commit,
                temp,
                key=key,
                bucket=bucket,
                meta=_ObjectMeta(content_type, dict(metadata or {}), etag),
            )
        finally:
            await asyncio.to_thread(temp.unlink, missing_ok=True)
        return etag


__all__: list[str] = [
    "DEFAULT_LOCAL_MAX_UPLOAD_BYTES",
    "DEFAULT_LOCAL_STORAGE_ROUTE_PREFIX",
    "LOCAL_GET_LINK_PARAMS",
    "LOCAL_META_SUFFIX",
    "LOCAL_POST_LINK_PARAMS",
    "LOCAL_PRESIGN_MAX_EXPIRES",
    "LOCAL_STORAGE_CHUNK_SIZE",
    "LOCAL_STORAGE_GET_PURPOSE",
    "LOCAL_STORAGE_POST_PURPOSE",
    "LOCAL_STORAGE_PUT_PURPOSE",
    "LocalObjectNotFoundError",
    "LocalObjectStorageClient",
    "bound_purpose",
]
