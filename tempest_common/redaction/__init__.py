"""Hide credentials and personal data: in free text, for display, in metrics.

* :class:`RedactionPolicy` describes what to hide: secret-named keys and
  secret-shaped values (e-mail, ``Bearer``, JWT, capability URLs).
* :class:`RedactionFilter` applies a policy to a :class:`logging.LogRecord`
  before any formatter sees it.
* :func:`make_sentry_before_send` runs a policy over a Sentry event, in place.
* :func:`redact_capability_url` hides the token of a capability URL.
* :func:`mask_email`, :func:`mask_person_name` and :func:`mask_ip` show just
  enough of one value for a person to recognize it.
* :func:`hash_client_ip` counts a client without storing its address.
"""

from tempest_common.redaction.client_ip import CLIENT_HASH_LENGTH as CLIENT_HASH_LENGTH
from tempest_common.redaction.client_ip import IPV6_CLIENT_PREFIX as IPV6_CLIENT_PREFIX
from tempest_common.redaction.client_ip import hash_client_ip as hash_client_ip
from tempest_common.redaction.client_ip import (
    normalize_client_ip as normalize_client_ip,
)
from tempest_common.redaction.masking import DISPLAY_MASK as DISPLAY_MASK
from tempest_common.redaction.masking import NAME_PARTICLES as NAME_PARTICLES
from tempest_common.redaction.masking import mask_email as mask_email
from tempest_common.redaction.masking import mask_ip as mask_ip
from tempest_common.redaction.masking import mask_person_name as mask_person_name
from tempest_common.redaction.policy import BEARER_PATTERN as BEARER_PATTERN
from tempest_common.redaction.policy import (
    CAPABILITY_PATH_PATTERN as CAPABILITY_PATH_PATTERN,
)
from tempest_common.redaction.policy import (
    CAPABILITY_PATH_SEGMENTS as CAPABILITY_PATH_SEGMENTS,
)
from tempest_common.redaction.policy import (
    CAPABILITY_QUERY_PATTERN as CAPABILITY_QUERY_PATTERN,
)
from tempest_common.redaction.policy import DEFAULT_REDACT_KEYS as DEFAULT_REDACT_KEYS
from tempest_common.redaction.policy import (
    DEFAULT_REDACT_PATTERNS as DEFAULT_REDACT_PATTERNS,
)
from tempest_common.redaction.policy import EMAIL_PATTERN as EMAIL_PATTERN
from tempest_common.redaction.policy import JWT_PATTERN as JWT_PATTERN
from tempest_common.redaction.policy import REDACTED as REDACTED
from tempest_common.redaction.policy import SECRET_KEY_PATTERN as SECRET_KEY_PATTERN
from tempest_common.redaction.policy import RedactedValue as RedactedValue
from tempest_common.redaction.policy import RedactionFilter as RedactionFilter
from tempest_common.redaction.policy import RedactionPolicy as RedactionPolicy
from tempest_common.redaction.policy import (
    redact_capability_url as redact_capability_url,
)
from tempest_common.redaction.sentry import SENTRY_FILTERED as SENTRY_FILTERED
from tempest_common.redaction.sentry import SENTRY_META_KEY as SENTRY_META_KEY
from tempest_common.redaction.sentry import SentryBeforeSend as SentryBeforeSend
from tempest_common.redaction.sentry import (
    make_sentry_before_send as make_sentry_before_send,
)

__all__: list[str] = [
    "BEARER_PATTERN",
    "CAPABILITY_PATH_PATTERN",
    "CAPABILITY_PATH_SEGMENTS",
    "CAPABILITY_QUERY_PATTERN",
    "CLIENT_HASH_LENGTH",
    "DEFAULT_REDACT_KEYS",
    "DEFAULT_REDACT_PATTERNS",
    "DISPLAY_MASK",
    "EMAIL_PATTERN",
    "IPV6_CLIENT_PREFIX",
    "JWT_PATTERN",
    "NAME_PARTICLES",
    "REDACTED",
    "SECRET_KEY_PATTERN",
    "SENTRY_FILTERED",
    "SENTRY_META_KEY",
    "RedactedValue",
    "RedactionFilter",
    "RedactionPolicy",
    "SentryBeforeSend",
    "hash_client_ip",
    "make_sentry_before_send",
    "mask_email",
    "mask_ip",
    "mask_person_name",
    "normalize_client_ip",
    "redact_capability_url",
]
