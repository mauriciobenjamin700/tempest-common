"""Listing, removal and re-encryption methods of the local object store.

:class:`~tempest_common.storage.LocalObjectStorageClient` inherits them
from :class:`_LocalMaintenanceMixin`.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterable
from pathlib import Path
from typing import IO

from tempest_common.errors import make_error
from tempest_common.storage._local_base import (
    _META_DIR,
    _OBJECTS_DIR,
    LOCAL_STORAGE_CHUNK_SIZE,
    _LocalClientSurface,
    _ObjectMeta,
    _segment_ok,
)
from tempest_common.storage.errors import StorageIntegrityError
from tempest_common.storage.local_crypto import EncryptedHeader, LocalObjectCipher
from tempest_common.storage.s3_client import ObjectDeleteError


class _LocalMaintenanceMixin(_LocalClientSurface):
    """List and remove objects and buckets, and (re)encrypt stored files."""

    def _list_sync(self, prefix: str, bucket: str | None, recursive: bool) -> list[str]:
        """List keys under ``prefix``; the blocking half of :meth:`list_objects`.

        Args:
            prefix (str): Key prefix.
            bucket (str | None): Bucket; ``None`` for the default.
            recursive (bool): Descend into subdirectories.

        Returns:
            list[str]: Matching keys, sorted.
        """
        root = self.base_dir / _OBJECTS_DIR / self._bucket(bucket)
        if not root.is_dir():
            return []
        found: list[str] = []
        if recursive:
            for path in root.rglob("*"):
                if path.is_file():
                    key = path.relative_to(root).as_posix()
                    if key.startswith(prefix):
                        found.append(key)
            return sorted(found)
        directory, _, _ = prefix.rpartition("/")
        if directory and (
            directory.startswith("/")
            or not all(_segment_ok(part) for part in directory.split("/"))
        ):
            return []
        resolved_root = root.resolve()
        level = (resolved_root / directory).resolve() if directory else resolved_root
        if level != resolved_root and resolved_root not in level.parents:
            return []
        if not level.is_dir():
            return []
        for path in level.iterdir():
            key = path.relative_to(resolved_root).as_posix()
            if path.is_dir():
                key += "/"
            if key.startswith(prefix):
                found.append(key)
        return sorted(found)

    async def list_objects(
        self,
        prefix: str = "",
        *,
        bucket: str | None = None,
        recursive: bool = True,
    ) -> list[str]:
        """List object keys under ``prefix``, sorted.

        Args:
            prefix (str): Prefix filter.
            bucket (str | None): Source bucket.
            recursive (bool): ``True`` lists recursively; ``False`` lists
                one level with directory entries ending in ``/``.

        Returns:
            list[str]: Matching keys; ``[]`` for an empty or missing bucket.

        Raises:
            ValueError: When the bucket is invalid.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        return await asyncio.to_thread(self._list_sync, prefix, bucket, recursive)

    def _prune(self, path: Path, stop: Path) -> None:
        """Remove empty parent directories of ``path`` up to ``stop``.

        Args:
            path (Path): A file that was just removed.
            stop (Path): Directory never removed (the bucket root).
        """
        parent = path.parent
        while parent != stop and stop in parent.parents:
            try:
                parent.rmdir()
            except OSError:
                return
            parent = parent.parent

    def _remove_sync(self, key: str, bucket: str | None) -> None:
        """Delete one object and its metadata; missing is not an error.

        Args:
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.
        """
        target = self._bucket(bucket)
        path = self.object_path(key, bucket=bucket)
        meta = self._meta_path(key, bucket)
        path.unlink(missing_ok=True)
        meta.unlink(missing_ok=True)
        self._prune(path, (self.base_dir / _OBJECTS_DIR / target).resolve())
        self._prune(meta, (self.base_dir / _META_DIR / target).resolve())

    async def remove_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        version_id: str | None = None,
    ) -> None:
        """Delete one object; a missing key is not an error.

        Args:
            key (str): Object key.
            bucket (str | None): Target bucket.
            version_id (str | None): Accepted for signature parity; a disk
                keeps no versions.

        Raises:
            ValueError: When the bucket or key is invalid.
            OSError: When the file cannot be removed.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        del version_id
        self._check_enabled()
        await asyncio.to_thread(self._remove_sync, key, bucket)

    def _remove_many_sync(
        self,
        keys: Iterable[str],
        bucket: str | None,
    ) -> list[ObjectDeleteError]:
        """Delete many objects; the blocking half of :meth:`remove_objects`.

        Args:
            keys (Iterable[str]): Object keys; duplicates collapse.
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            list[ObjectDeleteError]: Per-key errors.
        """
        errors: list[ObjectDeleteError] = []
        for key in dict.fromkeys(keys):
            try:
                self._remove_sync(key, bucket)
            except PermissionError as exc:
                errors.append(ObjectDeleteError(key, "AccessDenied", str(exc)))
            except (OSError, ValueError) as exc:
                errors.append(ObjectDeleteError(key, "InternalError", str(exc)))
        return errors

    async def remove_objects(
        self,
        keys: Iterable[str],
        *,
        bucket: str | None = None,
    ) -> list[ObjectDeleteError]:
        """Delete many objects, reporting the ones that could not go.

        Args:
            keys (Iterable[str]): Object keys; duplicates collapse.
            bucket (str | None): Target bucket.

        Returns:
            list[ObjectDeleteError]: Keys that failed to delete; ``[]``
            when all succeeded.

        Raises:
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        return await asyncio.to_thread(self._remove_many_sync, list(keys), bucket)

    def _require_cipher(self) -> LocalObjectCipher:
        """Return the key ring, refusing a store without one.

        Returns:
            LocalObjectCipher: The key ring.

        Raises:
            ValueError: When the store has no ``encryption_keys``.
        """
        if self._cipher is None:
            raise ValueError("this store has no encryption_keys to encrypt with")
        return self._cipher

    @staticmethod
    def _sealed_by_ring(
        handle: IO[bytes],
        cipher: LocalObjectCipher,
        *,
        file_size: int,
        object_name: str,
    ) -> bool:
        """Tell an encrypted object from a plaintext one during migration.

        Before encryption is on, an object's bytes are whatever its
        uploader sent, so the magic alone proves nothing. The object
        counts as encrypted only when its header parses **and** its first
        block authenticates under a key of the ring with this object's
        associated data. A header that does not parse is not the format,
        so the file is plaintext.

        Args:
            handle (IO[bytes]): The object, positioned at byte 0.
            cipher (LocalObjectCipher): The key ring.
            file_size (int): Size of the file on disk.
            object_name (str): ``<bucket>/<key>``, bound into every block.

        Returns:
            bool: ``True`` when the object is already sealed by the ring;
            ``False`` for plaintext, with ``handle`` rewound to byte 0.

        Raises:
            StorageIntegrityError: When the header is well formed but does
                not verify -- a key id outside the ring, or a block that
                fails authentication. Neither can be told apart from a
                genuine object under a retired key, so it is neither
                skipped nor wrapped a second time.
        """
        try:
            header = EncryptedHeader.read(handle)
        except StorageIntegrityError:
            handle.seek(0)
            return False
        if header is None:
            return False
        cipher.reader(
            handle, header, file_size=file_size, object_name=object_name
        ).read_block(0)
        return True

    def _rewrite_sync(self, key: str, bucket: str | None, *, rotate: bool) -> bool:
        """Rewrite one object sealed with the write key, when needed.

        Args:
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.
            rotate (bool): ``True`` rotates older encrypted objects;
                ``False`` encrypts plaintext objects.

        Returns:
            bool: ``True`` when rewritten.

        Raises:
            StorageIntegrityError: When an object to rotate fails to
                decrypt, or when an object to encrypt carries a well-formed
                header that does not verify.
        """
        cipher = self._require_cipher()
        path = self.object_path(key, bucket=bucket)
        try:
            handle = path.open("rb")
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
            return False
        with handle:
            before = os.fstat(handle.fileno())
            object_name = self._object_name(key, bucket)
            source: Iterable[bytes]
            if rotate:
                header = EncryptedHeader.read(handle)
                if header is None or header.key_id == cipher.write_key_id:
                    return False
                source = cipher.reader(
                    handle,
                    header,
                    file_size=before.st_size,
                    object_name=object_name,
                ).iter_range(0, None)
            else:
                if self._sealed_by_ring(
                    handle, cipher, file_size=before.st_size, object_name=object_name
                ):
                    return False
                source = iter(lambda: handle.read(LOCAL_STORAGE_CHUNK_SIZE), b"")
            meta = self._read_meta(key, bucket)
            out, temp = self._temp_file()
            try:
                writer = self._writer(out, key, bucket)
                try:
                    for chunk in source:
                        writer.write(chunk)
                    etag = writer.finish()
                finally:
                    writer.close()
                try:
                    after = path.stat()
                except FileNotFoundError:
                    return False
                if (after.st_ino, after.st_size, after.st_mtime_ns) != (
                    before.st_ino,
                    before.st_size,
                    before.st_mtime_ns,
                ):
                    return False
                self._commit(
                    temp,
                    key=key,
                    bucket=bucket,
                    meta=_ObjectMeta(
                        meta.content_type
                        if meta is not None
                        else "application/octet-stream",
                        dict(meta.metadata) if meta is not None else {},
                        etag,
                    ),
                )
            finally:
                temp.unlink(missing_ok=True)
        return True

    def _rewrite_all_sync(
        self, prefix: str, bucket: str | None, *, rotate: bool
    ) -> int:
        """Run :meth:`_rewrite_sync` over every key under ``prefix``.

        Args:
            prefix (str): Key prefix.
            bucket (str | None): Bucket; ``None`` for the default.
            rotate (bool): Forwarded to :meth:`_rewrite_sync`.

        One object that fails is set aside and the walk goes on, so a
        single planted or damaged file cannot leave every key after it in
        plaintext (or under the old key). The failures are raised together
        at the end.

        Returns:
            int: Objects rewritten.

        Raises:
            StorageIntegrityError: After the walk, when any object failed.
                ``reason`` is the first failure's, and ``failed_keys``
                names every failed key in listing order; ``details`` stays
                free of keys.
        """
        self._require_cipher()
        rewritten = 0
        failures: list[tuple[str, str]] = []
        for key in self._list_sync(prefix, bucket, True):
            try:
                rewritten += self._rewrite_sync(key, bucket, rotate=rotate)
            except StorageIntegrityError as exc:
                failures.append((key, exc.reason))
        if failures:
            error = make_error(
                StorageIntegrityError,
                f"{len(failures)} object(s) could not be "
                f"{'re-encrypted' if rotate else 'encrypted'}; "
                f"{rewritten} were rewritten",
                details={"reason": failures[0][1]},
            )
            error.failed_keys = tuple(key for key, _ in failures)
            raise error
        return rewritten

    async def encrypt_existing(
        self,
        prefix: str = "",
        *,
        bucket: str | None = None,
    ) -> int:
        """Encrypt every plaintext object under ``prefix`` with the write key.

        Args:
            prefix (str): Only keys starting with it.
            bucket (str | None): Bucket; ``None`` for the default.

        An object already counts as encrypted only when its header parses
        and its first block authenticates under the ring -- the magic bytes
        alone are whatever the uploader sent. A file whose header does not
        parse is plaintext and is encrypted. A well-formed header that does
        not verify (a key id outside the ring, a forged block) is reported,
        not skipped and not wrapped again, and the walk goes on.

        Returns:
            int: Objects encrypted by this call.

        Raises:
            ValueError: When the client has no ``encryption_keys`` or the
                bucket is invalid.
            StorageIntegrityError: After every other object was handled,
                when one or more carried a header that does not verify;
                ``failed_keys`` names them.
            OSError: When a file cannot be read or written.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        return await asyncio.to_thread(
            self._rewrite_all_sync, prefix, bucket, rotate=False
        )

    async def reencrypt(
        self,
        prefix: str = "",
        *,
        bucket: str | None = None,
    ) -> int:
        """Rewrite objects sealed with an older key under the write key.

        Args:
            prefix (str): Only keys starting with it.
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            int: Objects rewritten by this call.

        Raises:
            ValueError: When the client has no ``encryption_keys`` or the
                bucket is invalid.
            StorageIntegrityError: After every other object was rotated,
                when one or more failed to decrypt; ``failed_keys`` names
                them.
            OSError: When a file cannot be read or written.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        return await asyncio.to_thread(
            self._rewrite_all_sync, prefix, bucket, rotate=True
        )

    def _bucket_dir(self, bucket: str | None) -> Path:
        """Return the directory that holds a bucket's objects.

        Args:
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            Path: The directory; it may not exist.
        """
        return self.base_dir / _OBJECTS_DIR / self._bucket(bucket)

    async def bucket_exists(self, bucket: str | None = None) -> bool:
        """Tell whether the bucket has a directory on disk.

        A bucket comes to exist through :meth:`ensure_bucket` or its first
        object, and stays after its last object is removed.

        Args:
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            bool: ``True`` when it does.

        Raises:
            ValueError: When the bucket name is invalid.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        return await asyncio.to_thread(self._bucket_dir(bucket).is_dir)

    async def ensure_bucket(self, bucket: str | None = None) -> bool:
        """Create the bucket's directory when it does not exist yet.

        Writing an object creates it too, so on disk this only matters to
        code that also runs over S3, where a write to a missing bucket
        fails.

        Args:
            bucket (str | None): Bucket; ``None`` for the default.

        Returns:
            bool: ``True`` when created, ``False`` when it already existed.

        Raises:
            ValueError: When the bucket name is invalid.
            OSError: When the directory cannot be created.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        path = self._bucket_dir(bucket)

        def _ensure() -> bool:
            try:
                path.mkdir(parents=True)
            except FileExistsError:
                if path.is_dir():
                    return False
                raise
            return True

        return await asyncio.to_thread(_ensure)

    def _list_buckets_sync(self) -> list[str]:
        """List bucket directories; the blocking half of :meth:`list_buckets`.

        Returns:
            list[str]: Bucket names, sorted.
        """
        root = self.base_dir / _OBJECTS_DIR
        return sorted(
            path.name
            for path in root.iterdir()
            if path.is_dir() and not path.name.startswith(".")
        )

    async def list_buckets(self) -> list[str]:
        """List the buckets that hold at least one directory on disk.

        Returns:
            list[str]: Bucket names, sorted; ``[]`` for an empty store.

        Raises:
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        return await asyncio.to_thread(self._list_buckets_sync)


__all__: list[str] = ["_LocalMaintenanceMixin"]
