"""Context variables shared across a request.

:data:`request_id_ctx` holds the correlation id of the request being served.
The web layer writes it (``RequestIDMiddleware`` in ``tempest-fastapi-sdk``)
and :class:`~tempest_common.http.HTTPClient` reads it to forward
``X-Request-ID`` on outbound calls, so both must hold this same object.
"""

from tempest_common.context.request_id import clear_request_id as clear_request_id
from tempest_common.context.request_id import get_request_id as get_request_id
from tempest_common.context.request_id import request_id_ctx as request_id_ctx
from tempest_common.context.request_id import set_request_id as set_request_id

__all__: list[str] = [
    "clear_request_id",
    "get_request_id",
    "request_id_ctx",
    "set_request_id",
]
