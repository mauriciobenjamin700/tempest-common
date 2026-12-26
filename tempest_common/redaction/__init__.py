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
* :func:`redact_request_url` hides every credential of a request path or query,
  with the names :func:`register_credential_query_keys` added.
* :func:`init_sentry` turns Sentry on, the same way in the API and in the
  workers, with that redaction installed.
* :func:`describe_exception` and :func:`safe_exc_info` describe and log an
  exception without the value that caused it.
"""

from tempest_common.redaction.client_ip import CLIENT_HASH_LENGTH as CLIENT_HASH_LENGTH
from tempest_common.redaction.client_ip import IPV6_CLIENT_PREFIX as IPV6_CLIENT_PREFIX
from tempest_common.redaction.client_ip import hash_client_ip as hash_client_ip
from tempest_common.redaction.client_ip import (
    normalize_client_ip as normalize_client_ip,
)
from tempest_common.redaction.exceptions import (
    MAX_DESCRIBED_ERRORS as MAX_DESCRIBED_ERRORS,
)
from tempest_common.redaction.exceptions import (
    WITHHELD_VALIDATION_MESSAGE as WITHHELD_VALIDATION_MESSAGE,
)
from tempest_common.redaction.exceptions import ExceptionRedactor as ExceptionRedactor
from tempest_common.redaction.exceptions import RedactedError as RedactedError
from tempest_common.redaction.exceptions import describe_exception as describe_exception
from tempest_common.redaction.exceptions import (
    describe_validation_error as describe_validation_error,
)
from tempest_common.redaction.exceptions import (
    describe_validation_errors as describe_validation_errors,
)
from tempest_common.redaction.exceptions import dotted_type_name as dotted_type_name
from tempest_common.redaction.exceptions import (
    register_exception_describer as register_exception_describer,
)
from tempest_common.redaction.exceptions import safe_exc_info as safe_exc_info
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
from tempest_common.redaction.policy import (
    CREDENTIAL_QUERY_TEXT_PATTERN as CREDENTIAL_QUERY_TEXT_PATTERN,
)
from tempest_common.redaction.policy import DEFAULT_REDACT_KEYS as DEFAULT_REDACT_KEYS
from tempest_common.redaction.policy import (
    DEFAULT_REDACT_PATTERNS as DEFAULT_REDACT_PATTERNS,
)
from tempest_common.redaction.policy import EMAIL_PATTERN as EMAIL_PATTERN
from tempest_common.redaction.policy import JWT_PATTERN as JWT_PATTERN
from tempest_common.redaction.policy import REDACTED as REDACTED
from tempest_common.redaction.policy import SECRET_KEY_PATTERN as SECRET_KEY_PATTERN
from tempest_common.redaction.policy import (
    TEXT_CREDENTIAL_QUERY_KEYS as TEXT_CREDENTIAL_QUERY_KEYS,
)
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
from tempest_common.redaction.sentry_init import (
    SENTRY_COMPONENT_TAG as SENTRY_COMPONENT_TAG,
)
from tempest_common.redaction.sentry_init import (
    SENTRY_INSTALL_HINT as SENTRY_INSTALL_HINT,
)
from tempest_common.redaction.sentry_init import (
    SentryComponentEnum as SentryComponentEnum,
)
from tempest_common.redaction.sentry_init import (
    SentrySettingsLike as SentrySettingsLike,
)
from tempest_common.redaction.sentry_init import init_sentry as init_sentry
from tempest_common.redaction.url_redaction import (
    CREDENTIAL_QUERY_KEYS as CREDENTIAL_QUERY_KEYS,
)
from tempest_common.redaction.url_redaction import (
    CREDENTIAL_QUERY_PATTERN as CREDENTIAL_QUERY_PATTERN,
)
from tempest_common.redaction.url_redaction import (
    credential_query_keys as credential_query_keys,
)
from tempest_common.redaction.url_redaction import (
    credential_query_pattern as credential_query_pattern,
)
from tempest_common.redaction.url_redaction import (
    redact_request_url as redact_request_url,
)
from tempest_common.redaction.url_redaction import (
    register_credential_query_keys as register_credential_query_keys,
)

__all__: list[str] = [
    "BEARER_PATTERN",
    "CAPABILITY_PATH_PATTERN",
    "CAPABILITY_PATH_SEGMENTS",
    "CAPABILITY_QUERY_PATTERN",
    "CLIENT_HASH_LENGTH",
    "CREDENTIAL_QUERY_KEYS",
    "CREDENTIAL_QUERY_PATTERN",
    "CREDENTIAL_QUERY_TEXT_PATTERN",
    "DEFAULT_REDACT_KEYS",
    "DEFAULT_REDACT_PATTERNS",
    "DISPLAY_MASK",
    "EMAIL_PATTERN",
    "IPV6_CLIENT_PREFIX",
    "JWT_PATTERN",
    "MAX_DESCRIBED_ERRORS",
    "NAME_PARTICLES",
    "REDACTED",
    "SECRET_KEY_PATTERN",
    "SENTRY_COMPONENT_TAG",
    "SENTRY_FILTERED",
    "SENTRY_INSTALL_HINT",
    "SENTRY_META_KEY",
    "TEXT_CREDENTIAL_QUERY_KEYS",
    "WITHHELD_VALIDATION_MESSAGE",
    "ExceptionRedactor",
    "RedactedError",
    "RedactedValue",
    "RedactionFilter",
    "RedactionPolicy",
    "SentryBeforeSend",
    "SentryComponentEnum",
    "SentrySettingsLike",
    "credential_query_keys",
    "credential_query_pattern",
    "describe_exception",
    "describe_validation_error",
    "describe_validation_errors",
    "dotted_type_name",
    "hash_client_ip",
    "init_sentry",
    "make_sentry_before_send",
    "mask_email",
    "mask_ip",
    "mask_person_name",
    "normalize_client_ip",
    "redact_capability_url",
    "redact_request_url",
    "register_credential_query_keys",
    "register_exception_describer",
    "safe_exc_info",
]
