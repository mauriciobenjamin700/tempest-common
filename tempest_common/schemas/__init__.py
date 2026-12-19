"""Pydantic base schema shared by every Tempest package.

:class:`BaseSchema` carries the configuration every DTO shares (extra fields
ignored, ORM attributes accepted, enum values serialized, strings stripped,
assignments validated) plus ``to_dict``/``to_json``.
"""

from tempest_common.schemas.base import BaseSchema as BaseSchema

__all__: list[str] = [
    "BaseSchema",
]
