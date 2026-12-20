"""Constants, link purposes and building blocks of the local object store.

Split out of :mod:`tempest_common.storage.local_client`, which re-exports
every public name from its own path. Also holds
:class:`_LocalClientSurface`, the type-checking view of
:class:`~tempest_common.storage.LocalObjectStorageClient` shared by its
internal mixins.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any
from urllib.parse import urlencode

from tempest_common.storage.local_crypto import BlockEncryptor, LocalObjectCipher

DEFAULT_LOCAL_STORAGE_ROUTE_PREFIX: str = "/storage"
"""Default path prefix where the local storage signed routes are mounted."""

DEFAULT_LOCAL_MAX_UPLOAD_BYTES: int = 25 * 1024 * 1024
"""Default maximum body accepted by signed local uploads (25 MiB)."""

LOCAL_STORAGE_GET_PURPOSE: str = "tempest-local-storage-get"
"""Signing purpose of download links; a ``PUT`` link never verifies for it."""

LOCAL_STORAGE_PUT_PURPOSE: str = "tempest-local-storage-put"
"""Signing purpose of upload links; a ``GET`` link never verifies for it."""

LOCAL_STORAGE_POST_PURPOSE: str = "tempest-local-storage-post"
"""Signing purpose of size-capped form uploads."""

LOCAL_GET_LINK_PARAMS: tuple[str, ...] = ("filename", "media_type", "disposition")
"""Query parameters a download link may carry, bound into its signature."""

LOCAL_POST_LINK_PARAMS: tuple[str, ...] = ("max_bytes", "min_bytes", "content_type")
"""Query parameters a form-upload link carries, bound into its signature."""


def bound_purpose(purpose: str, params: dict[str, str]) -> str:
    """Bind a link's extra query parameters into its signing purpose.

    Args:
        purpose (str): The base purpose.
        params (dict[str, str]): Extra query parameters carried by the link.

    Returns:
        str: ``purpose`` alone, or followed by NUL and the sorted
        URL-encoded parameters.
    """
    if not params:
        return purpose
    return f"{purpose}\x00{urlencode(sorted(params.items()))}"


LOCAL_STORAGE_CHUNK_SIZE: int = 64 * 1024
"""Chunk size of reads and stream copies, the ``AsyncS3Client`` default."""

LOCAL_PRESIGN_MAX_EXPIRES: timedelta = timedelta(days=7)
"""Longest link lifetime accepted, matching the S3 limit."""

LOCAL_META_SUFFIX: str = ".meta.json"
"""Suffix of the metadata file beside each object in the ``meta/`` tree."""

_OBJECTS_DIR: str = "objects"
_META_DIR: str = "meta"
_TMP_DIR: str = "tmp"


class LocalObjectNotFoundError(FileNotFoundError):
    """Raised when a key is not stored in the bucket.

    A :class:`FileNotFoundError` carrying ``code = "NoSuchKey"`` so code
    written against S3 error codes can branch the same way.

    Attributes:
        code (str): Always ``"NoSuchKey"``.
        bucket (str): The bucket that was read.
        key (str): The key that is missing.
    """

    code: str = "NoSuchKey"

    def __init__(self, bucket: str, key: str) -> None:
        """Build the error.

        Args:
            bucket (str): The bucket that was read.
            key (str): The key that is missing.
        """
        self.bucket: str = bucket
        self.key: str = key
        super().__init__(f"NoSuchKey: {bucket}/{key}")


@dataclass(frozen=True, slots=True)
class _ObjectMeta:
    """Metadata stored beside an object's bytes.

    Attributes:
        content_type (str): MIME type given at write time.
        metadata (dict[str, str]): User metadata given at write time.
        etag (str): MD5 of the stored bytes, hex.
    """

    content_type: str
    metadata: dict[str, str]
    etag: str


class _ObjectWriter:
    """Write a payload to its temporary file, sealing it when encrypted."""

    def __init__(self, out: IO[bytes], encryptor: BlockEncryptor | None) -> None:
        """Keep the file and emit the header of an encrypted object.

        Args:
            out (IO[bytes]): Open temporary file.
            encryptor (BlockEncryptor | None): Object encryptor, or
                ``None`` for plaintext.
        """
        self._out: IO[bytes] = out
        self._encryptor: BlockEncryptor | None = encryptor
        self._digest: Any = hashlib.md5(usedforsecurity=False)
        if encryptor is not None:
            self._emit(encryptor.header.raw)

    def _emit(self, data: bytes) -> None:
        """Write bytes to the file and update the ETag digest.

        Args:
            data (bytes): Bytes as stored.
        """
        if data:
            self._digest.update(data)
            self._out.write(data)

    def write(self, chunk: bytes) -> None:
        """Take the next payload chunk.

        Args:
            chunk (bytes): Plaintext bytes.
        """
        if self._encryptor is None:
            self._emit(chunk)
        else:
            self._emit(self._encryptor.update(chunk))

    def finish(self) -> str:
        """Seal the last block, close the file and return the ETag.

        Returns:
            str: MD5 of the stored bytes, hex.
        """
        if self._encryptor is not None:
            self._emit(self._encryptor.finalize())
        self._out.close()
        return str(self._digest.hexdigest())

    def close(self) -> None:
        """Close the file without sealing; safe after :meth:`finish`."""
        self._out.close()


def _segment_ok(segment: str) -> bool:
    """Tell whether one path segment of a bucket or key is acceptable.

    Args:
        segment (str): Candidate segment.

    Returns:
        bool: ``False`` for empty, ``.``/``..``, backslash, NUL or
        metadata-suffixed segments.
    """
    return (
        bool(segment)
        and segment not in {".", ".."}
        and "\\" not in segment
        and "\x00" not in segment
        and not segment.endswith(LOCAL_META_SUFFIX)
    )


class _LocalClientSurface:
    """Type-checking view of :class:`LocalObjectStorageClient` for its mixins.

    Attributes:
        base_dir (Path): Resolved root of the store.
        public_url (str): Scheme and host links start with.
        route_prefix (str): Path signed routes live under.
        max_upload_bytes (int): Largest body signed uploads accept.
        enabled (bool): ``False`` makes every operation raise.
        allow_plaintext_read (bool): Whether plaintext objects are served
            when encryption is enabled.
    """

    base_dir: Path
    public_url: str
    route_prefix: str
    max_upload_bytes: int
    enabled: bool
    allow_plaintext_read: bool
    _secret: str
    _cipher: LocalObjectCipher | None

    if TYPE_CHECKING:

        def _object_name(self, key: str, bucket: str | None) -> str:
            """Name an object as its encrypted blocks are bound to it.

            Args:
                key (str): Object key.
                bucket (str | None): Bucket; ``None`` for the default.

            Returns:
                str: ``<bucket>/<key>``.
            """
            ...

        def _writer(
            self, out: IO[bytes], key: str, bucket: str | None
        ) -> _ObjectWriter:
            """Wrap a temporary file in the writer this store needs.

            Args:
                out (IO[bytes]): Open temporary file.
                key (str): Object key.
                bucket (str | None): Bucket; ``None`` for the default.

            Returns:
                _ObjectWriter: Sealing writer when encrypted, plain otherwise.
            """
            ...

        def _check_enabled(self) -> None:
            """Refuse the call when the integration is switched off.

            Raises:
                IntegrationDisabledError: When built with ``enabled=False``.
            """
            ...

        def _bucket(self, bucket: str | None) -> str:
            """Resolve and validate the bucket of a call.

            Args:
                bucket (str | None): Bucket; ``None`` for the default.

            Returns:
                str: The bucket name.
            """
            ...

        def object_path(self, key: str, *, bucket: str | None = None) -> Path:
            """Return where the bytes of ``key`` live on disk.

            Args:
                key (str): Object key.
                bucket (str | None): Bucket; ``None`` for the default.

            Returns:
                Path: File path (it may not exist).
            """
            ...

        def _meta_path(self, key: str, bucket: str | None) -> Path:
            """Return where the metadata of ``key`` lives on disk.

            Args:
                key (str): Object key.
                bucket (str | None): Bucket; ``None`` for the default.

            Returns:
                Path: Metadata file path.
            """
            ...

        def _temp_file(self) -> tuple[IO[bytes], Path]:
            """Open a fresh temporary file on the store's filesystem.

            Returns:
                tuple[IO[bytes], Path]: Open binary handle and its path.
            """
            ...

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
                meta (_ObjectMeta): Metadata to persist beside the object.
            """
            ...

        def _read_meta(self, key: str, bucket: str | None) -> _ObjectMeta | None:
            """Load the metadata stored beside an object.

            Args:
                key (str): Object key.
                bucket (str | None): Bucket; ``None`` for the default.

            Returns:
                _ObjectMeta | None: Metadata, or ``None`` when missing.
            """
            ...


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
    "bound_purpose",
]
