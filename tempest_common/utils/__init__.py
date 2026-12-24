"""Small helpers: dicts, UTC and local dates, URL passwords, runtime type checks.

``timezone_for_uf`` and the type-enforcement decorators load on first access:
the first needs :mod:`tempest_common.br` and the others pydantic, and the rest
of the package needs neither.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tempest_common.lazy import load_lazy_attribute
from tempest_common.utils.datetime import to_utc as to_utc
from tempest_common.utils.datetime import utcnow as utcnow
from tempest_common.utils.dict import modify_dict as modify_dict
from tempest_common.utils.local_time import format_local_date as format_local_date
from tempest_common.utils.local_time import (
    format_local_datetime as format_local_datetime,
)
from tempest_common.utils.local_time import format_local_time as format_local_time
from tempest_common.utils.local_time import iso_week_key as iso_week_key
from tempest_common.utils.local_time import local_date as local_date
from tempest_common.utils.local_time import local_day_end as local_day_end
from tempest_common.utils.local_time import local_day_start as local_day_start
from tempest_common.utils.local_time import month_key as month_key
from tempest_common.utils.local_time import to_local as to_local
from tempest_common.utils.url import mask_url_password as mask_url_password

if TYPE_CHECKING:
    from tempest_common.utils.runtime_types import (
        require_annotations as require_annotations,
    )
    from tempest_common.utils.runtime_types import strict_types as strict_types
    from tempest_common.utils.runtime_types import typed as typed
    from tempest_common.utils.uf_timezone import timezone_for_uf as timezone_for_uf

_LAZY_ATTRIBUTES: dict[str, str] = {
    "require_annotations": "tempest_common.utils.runtime_types",
    "strict_types": "tempest_common.utils.runtime_types",
    "timezone_for_uf": "tempest_common.utils.uf_timezone",
    "typed": "tempest_common.utils.runtime_types",
}
"""Exported name to the module that defines it, for the names loaded on access."""


if not TYPE_CHECKING:

    def __getattr__(name: str) -> object:
        """Load a lazy name, or a submodule, on first access.

        Args:
            name (str): The attribute being looked up.

        Returns:
            object: The exported object or the submodule.

        Raises:
            AttributeError: When the package has no such name.
        """
        return load_lazy_attribute(__name__, name, _LAZY_ATTRIBUTES, globals())


def __dir__() -> list[str]:
    """List the eager and the lazy names.

    Returns:
        list[str]: The names, sorted.
    """
    return sorted({*globals(), *_LAZY_ATTRIBUTES})


__all__: list[str] = [
    "format_local_date",
    "format_local_datetime",
    "format_local_time",
    "iso_week_key",
    "local_date",
    "local_day_end",
    "local_day_start",
    "mask_url_password",
    "modify_dict",
    "month_key",
    "require_annotations",
    "strict_types",
    "timezone_for_uf",
    "to_local",
    "to_utc",
    "typed",
    "utcnow",
]
