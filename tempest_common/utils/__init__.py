"""Small helpers: dict shaping, UTC datetimes and URL password masking."""

from tempest_common.utils.datetime import to_utc as to_utc
from tempest_common.utils.datetime import utcnow as utcnow
from tempest_common.utils.dict import modify_dict as modify_dict
from tempest_common.utils.url import mask_url_password as mask_url_password

__all__: list[str] = [
    "mask_url_password",
    "modify_dict",
    "to_utc",
    "utcnow",
]
