"""Hide every credential a request path or query string carries.

:func:`~tempest_common.redaction.redact_capability_url` hides the token segment
of capability routes and the ``signature=`` / ``*token=`` query values. Other
query parameters are credentials too:

* the OAuth callback (``?code=...&state=...``) carries the authorization code
  and the ``state`` the state cookie is compared against: a reader who holds
  both can replay a callback that was refused before the code exchange and log
  in as the victim;
* a stream opened with ``?ticket=...`` carries a ticket that opens one user's
  channel as many times as it is presented until it expires;
* a WebSocket handshake (``/ws?token=...``) carries the access token itself.

Those names are :data:`CREDENTIAL_QUERY_KEYS`. A web layer that lets the
application choose the parameter name calls
:func:`register_credential_query_keys` with it, so a renamed credential is
hidden as well.

:func:`redact_request_url` is the function to run on a request path or query
before it is written to a log, a trace, a metric label or an error report.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Final

from tempest_common.redaction.policy import REDACTED, redact_capability_url

CREDENTIAL_QUERY_KEYS: Final[tuple[str, ...]] = ("code", "state", "ticket", "token")
"""Query keys whose value is a credential by convention.

``code`` and ``state`` are the OAuth 2.0 authorization response (RFC 6749
§4.1.2), ``ticket`` opens an SSE stream and ``token`` authenticates a
WebSocket handshake. Names chosen by the application are added at run time
with :func:`register_credential_query_keys`; :func:`credential_query_keys`
returns both.
"""

_registered_keys: set[str] = set()
"""Names added by :func:`register_credential_query_keys`, process-wide."""


@lru_cache(maxsize=32)
def _compile_query_pattern(keys: tuple[str, ...]) -> re.Pattern[str]:
    """Compile the pattern that matches the value of any of ``keys``.

    Args:
        keys (tuple[str, ...]): The query keys, matched ignoring case.

    Returns:
        re.Pattern[str]: The pattern; only the value is part of the match.
    """
    alternatives = "|".join(
        f"(?<=[?&]{key}=)|(?<=^{key}=)" for key in map(re.escape, keys)
    )
    return re.compile(rf"(?:{alternatives})[^&#\s\"']+", re.IGNORECASE)


CREDENTIAL_QUERY_PATTERN: Final[re.Pattern[str]] = _compile_query_pattern(
    CREDENTIAL_QUERY_KEYS
)
"""The value of a :data:`CREDENTIAL_QUERY_KEYS` query parameter.

Only the value matches, so ``code=abc&state=xyz`` reads
``code=[REDACTED]&state=[REDACTED]`` and the line still says what was hidden.
The key must start the string or follow ``?`` / ``&``: ``country_code=BR`` is
left alone. It also works as a
:class:`~tempest_common.redaction.RedactionPolicy` ``extra_patterns``
entry. It is fixed at import and does not see registered names; use
:func:`credential_query_pattern` for those.
"""


def register_credential_query_keys(*names: str) -> None:
    """Declare query parameters that carry a credential.

    From the call on, :func:`redact_request_url` hides their value, and so do
    the default policy of :func:`~tempest_common.redaction.init_sentry` and,
    in a URL quoted inside a log line, the default
    :class:`~tempest_common.redaction.RedactionPolicy`. The
    registry is process-wide and only grows, and registering a name twice is
    harmless.

    Call it once for each route of yours that takes a credential in the query
    string. A router factory that receives the parameter name calls it itself.

    Args:
        *names (str): Parameter names, matched whole and ignoring case. An
            empty name is skipped.

    Examples:
        >>> register_credential_query_keys("invite_key")
        >>> redact_request_url("invite_key=abc&page=2")
        'invite_key=[REDACTED]&page=2'
    """
    _registered_keys.update(name.lower() for name in names if name)


def credential_query_keys() -> tuple[str, ...]:
    """Return every query key currently treated as a credential.

    Returns:
        tuple[str, ...]: :data:`CREDENTIAL_QUERY_KEYS` followed by the
        registered names, in alphabetical order.
    """
    return (
        *CREDENTIAL_QUERY_KEYS,
        *sorted(_registered_keys - {*CREDENTIAL_QUERY_KEYS}),
    )


def credential_query_pattern() -> re.Pattern[str]:
    """Return :data:`CREDENTIAL_QUERY_PATTERN` extended with the registered names.

    The result reflects the names registered so far: a pattern kept from
    before a router was built does not cover the parameter that router
    registers.

    Returns:
        re.Pattern[str]: The pattern for :func:`credential_query_keys`.
    """
    return _compile_query_pattern(credential_query_keys())


def redact_request_url(value: str, *, replacement: str = REDACTED) -> str:
    """Hide the credentials of a request path or query.

    Hides the values of :func:`credential_query_keys` and then runs
    :func:`~tempest_common.redaction.redact_capability_url`
    (capability path tokens, ``signature=`` and ``*token=`` values). Apply it
    to a path and to a query string separately, or to a full URL.

    Args:
        value (str): A request path, a raw query string (no leading ``?``
            needed) or a full URL.
        replacement (str): What a hidden value is written as.

    Returns:
        str: ``value`` with those credentials replaced.

    Examples:
        >>> redact_request_url("/auth/password-reset/abc123")
        '/auth/password-reset/[REDACTED]'
        >>> redact_request_url("code=4/0Ab&state=xyz")
        'code=[REDACTED]&state=[REDACTED]'
        >>> redact_request_url("/sse/stream?ticket=eyJhbGciOi")
        '/sse/stream?ticket=[REDACTED]'
    """
    value = credential_query_pattern().sub(lambda _match: replacement, value)
    return redact_capability_url(value, replacement=replacement)


__all__: list[str] = [
    "CREDENTIAL_QUERY_KEYS",
    "CREDENTIAL_QUERY_PATTERN",
    "credential_query_keys",
    "credential_query_pattern",
    "redact_request_url",
    "register_credential_query_keys",
]
