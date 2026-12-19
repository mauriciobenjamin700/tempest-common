"""Pydantic base schema and the response envelopes shared by every Tempest package.

:class:`BaseSchema` carries the configuration every DTO shares (extra fields
ignored, ORM attributes accepted, enum values serialized, strings stripped,
assignments validated) plus ``to_dict``/``to_json``.
:class:`BaseResponseSchema` and its mixins add ``id``/``is_active``/timestamps,
:class:`ErrorResponseSchema` is the error body, and
:func:`build_pagination_link_header` writes the RFC 8288 ``Link`` header.

The listing and search request schemas (offset, compact, cursor and
delta-sync pagination, :class:`BaseSearchSchema`) and their envelopes come
from ``tempest_fastapi_sdk.schemas.pagination`` and ``.search``; a refused
``order_by`` or search column is built through
:func:`tempest_common.errors.make_error`
(:class:`OrderByNotAllowedError`, or
:class:`~tempest_common.errors.InvalidInputError` for a search column).
"""

from tempest_common.schemas.base import BaseSchema as BaseSchema
from tempest_common.schemas.errors import ErrorResponseSchema as ErrorResponseSchema
from tempest_common.schemas.link_headers import (
    build_pagination_link_header as build_pagination_link_header,
)
from tempest_common.schemas.pagination import (
    DEFAULT_MAX_CURSOR_LIMIT as DEFAULT_MAX_CURSOR_LIMIT,
)
from tempest_common.schemas.pagination import (
    DEFAULT_MAX_PAGE_SIZE as DEFAULT_MAX_PAGE_SIZE,
)
from tempest_common.schemas.pagination import (
    BasePaginationFilterSchema as BasePaginationFilterSchema,
)
from tempest_common.schemas.pagination import (
    BasePaginationSchema as BasePaginationSchema,
)
from tempest_common.schemas.pagination import (
    CompactPaginationFilterSchema as CompactPaginationFilterSchema,
)
from tempest_common.schemas.pagination import (
    CompactPaginationSchema as CompactPaginationSchema,
)
from tempest_common.schemas.pagination import (
    CursorPaginationFilterSchema as CursorPaginationFilterSchema,
)
from tempest_common.schemas.pagination import (
    CursorPaginationSchema as CursorPaginationSchema,
)
from tempest_common.schemas.pagination import SyncFilterSchema as SyncFilterSchema
from tempest_common.schemas.pagination import (
    SyncPaginationSchema as SyncPaginationSchema,
)
from tempest_common.schemas.pagination import decode_cursor as decode_cursor
from tempest_common.schemas.pagination import encode_cursor as encode_cursor
from tempest_common.schemas.query_errors import (
    OrderByNotAllowedError as OrderByNotAllowedError,
)
from tempest_common.schemas.response import (
    ActiveFlagSchemaMixin as ActiveFlagSchemaMixin,
)
from tempest_common.schemas.response import BaseResponseSchema as BaseResponseSchema
from tempest_common.schemas.response import (
    PrimaryKeySchemaMixin as PrimaryKeySchemaMixin,
)
from tempest_common.schemas.response import (
    TimestampSchemaMixin as TimestampSchemaMixin,
)
from tempest_common.schemas.search import (
    DEFAULT_MAX_SEARCH_TERM as DEFAULT_MAX_SEARCH_TERM,
)
from tempest_common.schemas.search import BaseSearchSchema as BaseSearchSchema

__all__: list[str] = [
    "DEFAULT_MAX_CURSOR_LIMIT",
    "DEFAULT_MAX_PAGE_SIZE",
    "DEFAULT_MAX_SEARCH_TERM",
    "ActiveFlagSchemaMixin",
    "BasePaginationFilterSchema",
    "BasePaginationSchema",
    "BaseResponseSchema",
    "BaseSchema",
    "BaseSearchSchema",
    "CompactPaginationFilterSchema",
    "CompactPaginationSchema",
    "CursorPaginationFilterSchema",
    "CursorPaginationSchema",
    "ErrorResponseSchema",
    "OrderByNotAllowedError",
    "PrimaryKeySchemaMixin",
    "SyncFilterSchema",
    "SyncPaginationSchema",
    "TimestampSchemaMixin",
    "build_pagination_link_header",
    "decode_cursor",
    "encode_cursor",
]
