"""Small helpers without a home of their own: dict shaping and UTC datetimes."""

from tempest_common.utils.datetime import to_utc as to_utc
from tempest_common.utils.datetime import utcnow as utcnow
from tempest_common.utils.dict import modify_dict as modify_dict

__all__: list[str] = [
    "modify_dict",
    "to_utc",
    "utcnow",
]
