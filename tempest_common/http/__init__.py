"""Outbound HTTP: the async client, the retry policy and the egress check.

* :class:`HTTPClient` wraps ``httpx.AsyncClient`` with retries, a circuit
  breaker and ``X-Request-ID`` propagation.
* :class:`RetryPolicy` / :func:`async_retry` describe and run the backoff.
* :func:`pin_public_address` / :func:`is_public_address` refuse destinations
  inside the server's own network (the SSRF guard).
* :func:`form_encode` flattens a nested payload into the bracket-notation
  fields form-encoded APIs (Stripe) read.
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

__all__: list[str] = [
    "IPV4_COMPATIBLE_PREFIX",
    "NAT64_WELL_KNOWN_PREFIX",
    "REQUEST_ID_HEADER",
    "SITE_LOCAL_PREFIX",
    "CircuitOpenError",
    "HTTPClient",
    "HTTPFileContent",
    "HTTPFilePart",
    "HTTPRequestContent",
    "HTTPRequestData",
    "HTTPRequestFiles",
    "NonPublicAddressError",
    "Resolver",
    "RetryLogger",
    "RetryPolicy",
    "async_retry",
    "form_encode",
    "is_public_address",
    "pin_public_address",
    "system_resolver",
    "tls_name_matches",
]
