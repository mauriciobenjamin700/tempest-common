"""Credential redaction for log records and Sentry events.

* :class:`RedactionPolicy` describes what to hide: secret-named keys and
  secret-shaped values (e-mail, ``Bearer``, JWT, capability URLs).
* :class:`RedactionFilter` applies a policy to a :class:`logging.LogRecord`
  before any formatter sees it.
* :func:`make_sentry_before_send` runs a policy over a Sentry event, in place.
* :func:`redact_capability_url` hides the token of a capability URL.
"""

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
    "DEFAULT_REDACT_KEYS",
    "DEFAULT_REDACT_PATTERNS",
    "EMAIL_PATTERN",
    "JWT_PATTERN",
    "REDACTED",
    "SECRET_KEY_PATTERN",
    "SENTRY_FILTERED",
    "SENTRY_META_KEY",
    "RedactedValue",
    "RedactionFilter",
    "RedactionPolicy",
    "SentryBeforeSend",
    "make_sentry_before_send",
    "redact_capability_url",
]
