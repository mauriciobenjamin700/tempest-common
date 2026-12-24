"""Framework-free object-storage primitives: S3-compatible and local disk.

* :class:`AsyncS3Client` and :class:`BucketRoutedS3Client` wrap ``minio``
  (lazy import, ``[s3]`` extra) and translate upstream errors via
  :func:`tempest_common.errors.make_error`.
* :class:`LocalObjectStorageClient` stores objects atomically on disk with
  optional AES-256-GCM encryption at rest (:class:`LocalObjectCipher`, lazy
  ``cryptography`` import, ``[storage-encryption]`` extra) and signed links
  via :func:`tempest_common.security.sign_path`.
* :class:`SubjectObjectStorage` puts every object of a data subject under
  one prefix, so export lists it and erasure deletes it in batch.
* :func:`file_digest`, :func:`object_digest` and :func:`read_file_digest`
  compute a streamed SHA-256.
* :class:`DownloadableStore`, :class:`BucketCredentialLike` and
  :class:`~tempest_common.storage.tus.TusObjectClient` are the protocols.
* :class:`UploadStorage` is where an uploaded file goes:
  :class:`LocalUploadStorage` (a directory) and :class:`S3UploadStorage` (a
  bucket) implement it.
* :class:`ObjectStorageClient` is the protocol both clients satisfy: code
  that runs over a directory and over S3 names it. :class:`ReadableObjectStore`
  and :class:`DownloadableStore` are its read-only parts.
* :class:`ObjectUploadStorage` is an :class:`UploadStorage` over such a
  client, :func:`copy_storage` copies one store into another and
  :class:`StoredPathLayout` maps the paths a database keeps to buckets.
* :class:`BucketCredentialLike` and
  :class:`~tempest_common.storage.tus.TusObjectClient` are the other
  protocols.
* :mod:`tempest_common.storage.tus` provides :class:`TusUpload`,
  :class:`TusStore`, :class:`LocalTusStore` and :class:`S3TusStore`.
* Framework-free error classes live in
  :mod:`tempest_common.storage.errors`.

The FastAPI/Starlette pieces (``object_download_response``,
``download_response``, ``accel_redirect_response``, ``serve_object``,
``verify_link``, ``signature_dependency``, ``make_local_storage_router``
and ``make_tus_router``) stay in ``tempest-fastapi-sdk``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tempest_common.lazy import load_lazy_attribute

if TYPE_CHECKING:
    from tempest_common.storage._download import (
        DownloadableStore as DownloadableStore,
    )
    from tempest_common.storage.bucket_router import (
        BucketCredentialLike as BucketCredentialLike,
    )
    from tempest_common.storage.bucket_router import (
        BucketRoutedS3Client as BucketRoutedS3Client,
    )
    from tempest_common.storage.digest import file_digest as file_digest
    from tempest_common.storage.digest import object_digest as object_digest
    from tempest_common.storage.digest import (
        read_file_digest as read_file_digest,
    )
    from tempest_common.storage.client import ObjectStorageClient as ObjectStorageClient
    from tempest_common.storage.client import ReadableObjectStore as ReadableObjectStore
    from tempest_common.storage.copying import (
        DirectoryObjectSource as DirectoryObjectSource,
    )
    from tempest_common.storage.copying import StorageCopyReport as StorageCopyReport
    from tempest_common.storage.copying import copy_storage as copy_storage
    from tempest_common.storage.errors import (
        IntegrationDisabledError as IntegrationDisabledError,
    )
    from tempest_common.storage.errors import StorageError as StorageError
    from tempest_common.storage.errors import (
        StorageIntegrityError as StorageIntegrityError,
    )
    from tempest_common.storage.errors import (
        StorageObjectNotFoundError as StorageObjectNotFoundError,
    )
    from tempest_common.storage.errors import (
        StorageUnavailableError as StorageUnavailableError,
    )
    from tempest_common.storage.errors import (
        TusInvalidHeaderError as TusInvalidHeaderError,
    )
    from tempest_common.storage.local_client import (
        DEFAULT_LOCAL_MAX_UPLOAD_BYTES as DEFAULT_LOCAL_MAX_UPLOAD_BYTES,
    )
    from tempest_common.storage.local_client import (
        DEFAULT_LOCAL_STORAGE_ROUTE_PREFIX as DEFAULT_LOCAL_STORAGE_ROUTE_PREFIX,
    )
    from tempest_common.storage.local_client import (
        LOCAL_GET_LINK_PARAMS as LOCAL_GET_LINK_PARAMS,
    )
    from tempest_common.storage.local_client import (
        LOCAL_META_SUFFIX as LOCAL_META_SUFFIX,
    )
    from tempest_common.storage.local_client import (
        LOCAL_POST_LINK_PARAMS as LOCAL_POST_LINK_PARAMS,
    )
    from tempest_common.storage.local_client import (
        LOCAL_PRESIGN_MAX_EXPIRES as LOCAL_PRESIGN_MAX_EXPIRES,
    )
    from tempest_common.storage.local_client import (
        LOCAL_STORAGE_CHUNK_SIZE as LOCAL_STORAGE_CHUNK_SIZE,
    )
    from tempest_common.storage.local_client import (
        LOCAL_STORAGE_GET_PURPOSE as LOCAL_STORAGE_GET_PURPOSE,
    )
    from tempest_common.storage.local_client import (
        LOCAL_STORAGE_POST_PURPOSE as LOCAL_STORAGE_POST_PURPOSE,
    )
    from tempest_common.storage.local_client import (
        LOCAL_STORAGE_PUT_PURPOSE as LOCAL_STORAGE_PUT_PURPOSE,
    )
    from tempest_common.storage.local_client import (
        LocalObjectNotFoundError as LocalObjectNotFoundError,
    )
    from tempest_common.storage.local_client import (
        LocalObjectStorageClient as LocalObjectStorageClient,
    )
    from tempest_common.storage.local_client import (
        bound_purpose as bound_purpose,
    )
    from tempest_common.storage.local_crypto import (
        LOCAL_ENCRYPTION_BLOCK_SIZE as LOCAL_ENCRYPTION_BLOCK_SIZE,
    )
    from tempest_common.storage.local_crypto import (
        LOCAL_ENCRYPTION_FORMAT_VERSION as LOCAL_ENCRYPTION_FORMAT_VERSION,
    )
    from tempest_common.storage.local_crypto import (
        LOCAL_ENCRYPTION_KEY_BYTES as LOCAL_ENCRYPTION_KEY_BYTES,
    )
    from tempest_common.storage.local_crypto import (
        LOCAL_ENCRYPTION_MAGIC as LOCAL_ENCRYPTION_MAGIC,
    )
    from tempest_common.storage.local_crypto import (
        LocalObjectCipher as LocalObjectCipher,
    )
    from tempest_common.storage.object_upload import (
        ObjectUploadStorage as ObjectUploadStorage,
    )
    from tempest_common.storage.path_layout import StoredPathKind as StoredPathKind
    from tempest_common.storage.path_layout import StoredPathLayout as StoredPathLayout
    from tempest_common.storage.path_layout import check_object_key as check_object_key
    from tempest_common.storage.presign import (
        POST_FILE_FIELD as POST_FILE_FIELD,
    )
    from tempest_common.storage.presign import PresignedPost as PresignedPost
    from tempest_common.storage.s3_client import AsyncS3Client as AsyncS3Client
    from tempest_common.storage.s3_client import (
        ObjectDeleteError as ObjectDeleteError,
    )
    from tempest_common.storage.s3_client import ObjectStat as ObjectStat
    from tempest_common.storage.s3_client import PutObjectItem as PutObjectItem
    from tempest_common.storage.subject import (
        SubjectErasureError as SubjectErasureError,
    )
    from tempest_common.storage.subject import (
        SubjectObjectStorage as SubjectObjectStorage,
    )
    from tempest_common.storage.subject import (
        SubjectStorageClient as SubjectStorageClient,
    )
    from tempest_common.storage.tus import LocalTusStore as LocalTusStore
    from tempest_common.storage.tus import S3TusStore as S3TusStore
    from tempest_common.storage.tus import TusObjectClient as TusObjectClient
    from tempest_common.storage.tus import TusStore as TusStore
    from tempest_common.storage.tus import TusUpload as TusUpload
    from tempest_common.storage.upload_storage import (
        ContentValidator as ContentValidator,
    )
    from tempest_common.storage.upload_storage import (
        LocalUploadStorage as LocalUploadStorage,
    )
    from tempest_common.storage.upload_storage import (
        S3UploadStorage as S3UploadStorage,
    )
    from tempest_common.storage.upload_storage import (
        SupportsWebViewLink as SupportsWebViewLink,
    )
    from tempest_common.storage.upload_storage import (
        UploadResult as UploadResult,
    )
    from tempest_common.storage.upload_storage import (
        UploadStorage as UploadStorage,
    )

_LAZY_EXPORTS: dict[str, str] = {
    "DEFAULT_LOCAL_MAX_UPLOAD_BYTES": "tempest_common.storage.local_client",
    "DEFAULT_LOCAL_STORAGE_ROUTE_PREFIX": "tempest_common.storage.local_client",
    "LOCAL_ENCRYPTION_BLOCK_SIZE": "tempest_common.storage.local_crypto",
    "LOCAL_ENCRYPTION_FORMAT_VERSION": "tempest_common.storage.local_crypto",
    "LOCAL_ENCRYPTION_KEY_BYTES": "tempest_common.storage.local_crypto",
    "LOCAL_ENCRYPTION_MAGIC": "tempest_common.storage.local_crypto",
    "LOCAL_GET_LINK_PARAMS": "tempest_common.storage.local_client",
    "LOCAL_META_SUFFIX": "tempest_common.storage.local_client",
    "LOCAL_POST_LINK_PARAMS": "tempest_common.storage.local_client",
    "LOCAL_PRESIGN_MAX_EXPIRES": "tempest_common.storage.local_client",
    "LOCAL_STORAGE_CHUNK_SIZE": "tempest_common.storage.local_client",
    "LOCAL_STORAGE_GET_PURPOSE": "tempest_common.storage.local_client",
    "LOCAL_STORAGE_POST_PURPOSE": "tempest_common.storage.local_client",
    "LOCAL_STORAGE_PUT_PURPOSE": "tempest_common.storage.local_client",
    "POST_FILE_FIELD": "tempest_common.storage.presign",
    "AsyncS3Client": "tempest_common.storage.s3_client",
    "BucketCredentialLike": "tempest_common.storage.bucket_router",
    "BucketRoutedS3Client": "tempest_common.storage.bucket_router",
    "ContentValidator": "tempest_common.storage.upload_storage",
    "DirectoryObjectSource": "tempest_common.storage.copying",
    "DownloadableStore": "tempest_common.storage._download",
    "IntegrationDisabledError": "tempest_common.storage.errors",
    "LocalObjectCipher": "tempest_common.storage.local_crypto",
    "LocalObjectNotFoundError": "tempest_common.storage.local_client",
    "LocalObjectStorageClient": "tempest_common.storage.local_client",
    "LocalTusStore": "tempest_common.storage.tus",
    "LocalUploadStorage": "tempest_common.storage.upload_storage",
    "ObjectDeleteError": "tempest_common.storage.s3_client",
    "ObjectStat": "tempest_common.storage.s3_client",
    "ObjectStorageClient": "tempest_common.storage.client",
    "ObjectUploadStorage": "tempest_common.storage.object_upload",
    "PresignedPost": "tempest_common.storage.presign",
    "PutObjectItem": "tempest_common.storage.s3_client",
    "ReadableObjectStore": "tempest_common.storage.client",
    "S3TusStore": "tempest_common.storage.tus",
    "S3UploadStorage": "tempest_common.storage.upload_storage",
    "StorageCopyReport": "tempest_common.storage.copying",
    "StorageError": "tempest_common.storage.errors",
    "StorageIntegrityError": "tempest_common.storage.errors",
    "StorageObjectNotFoundError": "tempest_common.storage.errors",
    "StorageUnavailableError": "tempest_common.storage.errors",
    "SubjectErasureError": "tempest_common.storage.subject",
    "SubjectObjectStorage": "tempest_common.storage.subject",
    "SubjectStorageClient": "tempest_common.storage.subject",
    "StoredPathKind": "tempest_common.storage.path_layout",
    "StoredPathLayout": "tempest_common.storage.path_layout",
    "SupportsWebViewLink": "tempest_common.storage.upload_storage",
    "TusInvalidHeaderError": "tempest_common.storage.errors",
    "TusObjectClient": "tempest_common.storage.tus",
    "TusStore": "tempest_common.storage.tus",
    "TusUpload": "tempest_common.storage.tus",
    "UploadResult": "tempest_common.storage.upload_storage",
    "UploadStorage": "tempest_common.storage.upload_storage",
    "bound_purpose": "tempest_common.storage.local_client",
    "file_digest": "tempest_common.storage.digest",
    "object_digest": "tempest_common.storage.digest",
    "read_file_digest": "tempest_common.storage.digest",
    "check_object_key": "tempest_common.storage.path_layout",
    "copy_storage": "tempest_common.storage.copying",
}

__all__: list[str] = [
    "DEFAULT_LOCAL_MAX_UPLOAD_BYTES",
    "DEFAULT_LOCAL_STORAGE_ROUTE_PREFIX",
    "LOCAL_ENCRYPTION_BLOCK_SIZE",
    "LOCAL_ENCRYPTION_FORMAT_VERSION",
    "LOCAL_ENCRYPTION_KEY_BYTES",
    "LOCAL_ENCRYPTION_MAGIC",
    "LOCAL_GET_LINK_PARAMS",
    "LOCAL_META_SUFFIX",
    "LOCAL_POST_LINK_PARAMS",
    "LOCAL_PRESIGN_MAX_EXPIRES",
    "LOCAL_STORAGE_CHUNK_SIZE",
    "LOCAL_STORAGE_GET_PURPOSE",
    "LOCAL_STORAGE_POST_PURPOSE",
    "LOCAL_STORAGE_PUT_PURPOSE",
    "POST_FILE_FIELD",
    "AsyncS3Client",
    "BucketCredentialLike",
    "BucketRoutedS3Client",
    "ContentValidator",
    "DirectoryObjectSource",
    "DownloadableStore",
    "IntegrationDisabledError",
    "LocalObjectCipher",
    "LocalObjectNotFoundError",
    "LocalObjectStorageClient",
    "LocalTusStore",
    "LocalUploadStorage",
    "ObjectDeleteError",
    "ObjectStat",
    "ObjectStorageClient",
    "ObjectUploadStorage",
    "PresignedPost",
    "PutObjectItem",
    "ReadableObjectStore",
    "S3TusStore",
    "S3UploadStorage",
    "StorageCopyReport",
    "StorageError",
    "StorageIntegrityError",
    "StorageObjectNotFoundError",
    "StorageUnavailableError",
    "SubjectErasureError",
    "SubjectObjectStorage",
    "SubjectStorageClient",
    "StoredPathKind",
    "StoredPathLayout",
    "SupportsWebViewLink",
    "TusInvalidHeaderError",
    "TusObjectClient",
    "TusStore",
    "TusUpload",
    "UploadResult",
    "UploadStorage",
    "bound_purpose",
    "file_digest",
    "object_digest",
    "read_file_digest",
    "check_object_key",
    "copy_storage",
]


def __getattr__(name: str) -> object:
    """Resolve re-exported storage symbols lazily on first access.

    Args:
        name (str): Attribute name requested from this package.

    Returns:
        object: Resolved symbol or submodule.
    """
    return load_lazy_attribute(__name__, name, _LAZY_EXPORTS, globals())


def __dir__() -> list[str]:
    """List exported names for interactive discovery.

    Returns:
        list[str]: Exported attribute names.
    """
    return sorted({*globals(), *__all__})
