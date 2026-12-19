"""Enum bases whose members are real ``str``/``int`` instances.

:class:`BaseStrEnum` and :class:`BaseIntEnum` render the value under ``str()``
and f-strings and add ``values``/``keys``/``choices``/``from_value``.
:class:`LocaleEnum` lists common BCP-47 tags and :func:`normalize_locale_tag`
coerces a loose spelling into one of them.
"""

from tempest_common.enums.base import BaseIntEnum as BaseIntEnum
from tempest_common.enums.base import BaseStrEnum as BaseStrEnum
from tempest_common.enums.base import LocaleEnum as LocaleEnum
from tempest_common.enums.base import normalize_locale_tag as normalize_locale_tag

__all__: list[str] = [
    "BaseIntEnum",
    "BaseStrEnum",
    "LocaleEnum",
    "normalize_locale_tag",
]
