"""Message catalog with locale negotiation, framework-free.

:class:`MessageCatalog` resolves ``(locale, key)`` to a formatted message;
:func:`default_message_catalog` ships PT-BR + EN-US strings for the error
codes of :mod:`tempest_common.errors`, for every pydantic error type and
for the codes of the BR validators. :func:`parse_accept_language` reads a
raw ``Accept-Language`` value, so a FastAPI handler and a Django view
negotiate the same way.
"""

from tempest_common.i18n.catalog import DEFAULT_LOCALE as DEFAULT_LOCALE
from tempest_common.i18n.catalog import MessageCatalog as MessageCatalog
from tempest_common.i18n.catalog import (
    parse_accept_language as parse_accept_language,
)
from tempest_common.i18n.messages import (
    VALIDATION_KEY_PREFIX as VALIDATION_KEY_PREFIX,
)
from tempest_common.i18n.messages import (
    default_message_catalog as default_message_catalog,
)

__all__: list[str] = [
    "DEFAULT_LOCALE",
    "VALIDATION_KEY_PREFIX",
    "MessageCatalog",
    "default_message_catalog",
    "parse_accept_language",
]
