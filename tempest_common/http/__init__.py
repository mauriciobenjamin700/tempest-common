"""Outbound HTTP: the async client, the retry policy and the egress check.

* :class:`HTTPClient` wraps ``httpx.AsyncClient`` with retries, a circuit
  breaker and ``X-Request-ID`` propagation.
* :class:`RetryPolicy` / :func:`async_retry` describe and run the backoff.
* :func:`pin_public_address` / :func:`is_public_address` refuse destinations
  inside the server's own network (the SSRF guard).
* :func:`form_encode` flattens a nested payload into the bracket-notation
  fields form-encoded APIs (Stripe) read.
* :func:`is_not_modified`, :func:`if_range_allows` and
  :func:`resolve_byte_range` decide between ``200``, ``206``, ``304`` and
  ``416`` from the request headers.
"""

from tempest_common.http.client import REQUEST_ID_HEADER as REQUEST_ID_HEADER
from tempest_common.http.client import CircuitOpenError as CircuitOpenError
from tempest_common.http.client import HTTPClient as HTTPClient
from tempest_common.http.client import HTTPFileContent as HTTPFileContent
from tempest_common.http.client import HTTPFilePart as HTTPFilePart
from tempest_common.http.client import HTTPRequestContent as HTTPRequestContent
from tempest_common.http.client import HTTPRequestData as HTTPRequestData
from tempest_common.http.client import HTTPRequestFiles as HTTPRequestFiles
from tempest_common.http.egress import IPV4_COMPATIBLE_PREFIX as IPV4_COMPATIBLE_PREFIX
from tempest_common.http.egress import (
    NAT64_WELL_KNOWN_PREFIX as NAT64_WELL_KNOWN_PREFIX,
)
from tempest_common.http.egress import SITE_LOCAL_PREFIX as SITE_LOCAL_PREFIX
from tempest_common.http.egress import NonPublicAddressError as NonPublicAddressError
from tempest_common.http.egress import Resolver as Resolver
from tempest_common.http.egress import is_public_address as is_public_address
from tempest_common.http.egress import pin_public_address as pin_public_address
from tempest_common.http.egress import system_resolver as system_resolver
from tempest_common.http.egress import tls_name_matches as tls_name_matches
from tempest_common.http.forms import form_encode as form_encode
from tempest_common.http.retry import RetryLogger as RetryLogger
from tempest_common.http.retry import RetryPolicy as RetryPolicy
from tempest_common.http.retry import async_retry as async_retry
from tempest_common.http.validators import ByteRange as ByteRange
from tempest_common.http.validators import (
    RangeNotSatisfiableError as RangeNotSatisfiableError,
)
from tempest_common.http.validators import etag_matches as etag_matches
from tempest_common.http.validators import format_http_date as format_http_date
from tempest_common.http.validators import if_range_allows as if_range_allows
from tempest_common.http.validators import is_not_modified as is_not_modified
from tempest_common.http.validators import parse_http_date as parse_http_date
from tempest_common.http.validators import resolve_byte_range as resolve_byte_range
from tempest_common.http.validators import to_http_datetime as to_http_datetime

__all__: list[str] = [
    "IPV4_COMPATIBLE_PREFIX",
    "NAT64_WELL_KNOWN_PREFIX",
    "REQUEST_ID_HEADER",
    "SITE_LOCAL_PREFIX",
    "ByteRange",
    "CircuitOpenError",
    "HTTPClient",
    "HTTPFileContent",
    "HTTPFilePart",
    "HTTPRequestContent",
    "HTTPRequestData",
    "HTTPRequestFiles",
    "NonPublicAddressError",
    "RangeNotSatisfiableError",
    "Resolver",
    "RetryLogger",
    "RetryPolicy",
    "async_retry",
    "etag_matches",
    "form_encode",
    "format_http_date",
    "if_range_allows",
    "is_not_modified",
    "is_public_address",
    "parse_http_date",
    "pin_public_address",
    "resolve_byte_range",
    "system_resolver",
    "tls_name_matches",
    "to_http_datetime",
]
