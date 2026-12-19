"""Pydantic base schema and the response envelopes shared by every Tempest package.

:class:`BaseSchema` carries the configuration every DTO shares (extra fields
ignored, ORM attributes accepted, enum values serialized, strings stripped,
assignments validated) plus ``to_dict``/``to_json``.
:class:`BaseResponseSchema` and its mixins add ``id``/``is_active``/timestamps,
:class:`ErrorResponseSchema` is the error body, and
:func:`build_pagination_link_header` writes the RFC 8288 ``Link`` header.
"""

from tempest_common.schemas.base import BaseSchema as BaseSchema
from tempest_common.schemas.errors import ErrorResponseSchema as ErrorResponseSchema
from tempest_common.schemas.link_headers import (
    build_pagination_link_header as build_pagination_link_header,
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

__all__: list[str] = [
    "ActiveFlagSchemaMixin",
    "BaseResponseSchema",
    "BaseSchema",
    "ErrorResponseSchema",
    "PrimaryKeySchemaMixin",
    "TimestampSchemaMixin",
    "build_pagination_link_header",
]
