"""Framework-free server primitives for tus 1.0.0 resumable uploads.

:class:`LocalTusStore` persists uploads on disk and :class:`S3TusStore`
persists them in an S3-compatible bucket. The FastAPI router
(``make_tus_router``) stays in ``tempest-fastapi-sdk``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tempest_common.lazy import load_lazy_attribute

if TYPE_CHECKING:
    from tempest_common.storage.tus.models import (
        TUS_UPLOAD_ID_PATTERN as TUS_UPLOAD_ID_PATTERN,
    )
    from tempest_common.storage.tus.models import TUS_VERSION as TUS_VERSION
    from tempest_common.storage.tus.models import TusUpload as TusUpload
    from tempest_common.storage.tus.models import (
        encode_upload_metadata as encode_upload_metadata,
    )
    from tempest_common.storage.tus.models import http_date as http_date
    from tempest_common.storage.tus.models import (
        parse_upload_metadata as parse_upload_metadata,
    )
    from tempest_common.storage.tus.models import (
        sanitize_upload_filename as sanitize_upload_filename,
    )
    from tempest_common.storage.tus.s3_store import (
        DEFAULT_S3_TUS_MIN_CHUNK_SIZE as DEFAULT_S3_TUS_MIN_CHUNK_SIZE,
    )
    from tempest_common.storage.tus.s3_store import (
        TUS_ASSEMBLY_SPOOL_BYTES as TUS_ASSEMBLY_SPOOL_BYTES,
    )
    from tempest_common.storage.tus.s3_store import S3TusStore as S3TusStore
    from tempest_common.storage.tus.s3_store import (
        TusObjectClient as TusObjectClient,
    )
    from tempest_common.storage.tus.store import (
        TUS_STREAM_CHUNK_SIZE as TUS_STREAM_CHUNK_SIZE,
    )
    from tempest_common.storage.tus.store import LocalTusStore as LocalTusStore
    from tempest_common.storage.tus.store import TusStore as TusStore
    from tempest_common.storage.tus.store import (
        valid_upload_id as valid_upload_id,
    )

_LAZY_EXPORTS: dict[str, str] = {
    "DEFAULT_S3_TUS_MIN_CHUNK_SIZE": "tempest_common.storage.tus.s3_store",
    "TUS_ASSEMBLY_SPOOL_BYTES": "tempest_common.storage.tus.s3_store",
    "TUS_STREAM_CHUNK_SIZE": "tempest_common.storage.tus.store",
    "TUS_UPLOAD_ID_PATTERN": "tempest_common.storage.tus.models",
    "TUS_VERSION": "tempest_common.storage.tus.models",
    "LocalTusStore": "tempest_common.storage.tus.store",
    "S3TusStore": "tempest_common.storage.tus.s3_store",
    "TusObjectClient": "tempest_common.storage.tus.s3_store",
    "TusStore": "tempest_common.storage.tus.store",
    "TusUpload": "tempest_common.storage.tus.models",
    "encode_upload_metadata": "tempest_common.storage.tus.models",
    "http_date": "tempest_common.storage.tus.models",
    "parse_upload_metadata": "tempest_common.storage.tus.models",
    "sanitize_upload_filename": "tempest_common.storage.tus.models",
    "valid_upload_id": "tempest_common.storage.tus.store",
}

__all__: list[str] = [
    "DEFAULT_S3_TUS_MIN_CHUNK_SIZE",
    "TUS_ASSEMBLY_SPOOL_BYTES",
    "TUS_STREAM_CHUNK_SIZE",
    "TUS_UPLOAD_ID_PATTERN",
    "TUS_VERSION",
    "LocalTusStore",
    "S3TusStore",
    "TusObjectClient",
    "TusStore",
    "TusUpload",
    "encode_upload_metadata",
    "http_date",
    "parse_upload_metadata",
    "sanitize_upload_filename",
    "valid_upload_id",
]


def __getattr__(name: str) -> object:
    """Resolve re-exported tus symbols lazily on first access.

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
