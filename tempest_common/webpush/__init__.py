"""Web Push (VAPID) dispatch and subscription schemas, with no web framework.

* :class:`WebPushDispatcher` -- send a notification to one browser
  subscription, or fan it out to many, telling the dead subscriptions apart
  from the deliveries that merely failed.
* :class:`WebPushSubscriptionSchema`, :class:`WebPushKeysSchema` -- the JSON
  of the browser's ``PushSubscription.toJSON()``.
* :class:`WebPushPayloadSchema`, :class:`WebPushActionSchema` -- the
  notification, in the shape the service worker reads.

Sending needs the ``[webpush]`` extra (``pywebpush``), imported by the first
send; the schemas do not. Storing subscriptions and the subscribe route
belong to the service.
"""

from tempest_common.webpush.dispatcher import (
    WebPushConfigurationError as WebPushConfigurationError,
)
from tempest_common.webpush.dispatcher import WebPushDispatcher as WebPushDispatcher
from tempest_common.webpush.dispatcher import (
    WebPushEndpointRefusedError as WebPushEndpointRefusedError,
)
from tempest_common.webpush.dispatcher import WebPushError as WebPushError
from tempest_common.webpush.dispatcher import WebPushGoneError as WebPushGoneError
from tempest_common.webpush.schemas import WebPushActionSchema as WebPushActionSchema
from tempest_common.webpush.schemas import WebPushKeysSchema as WebPushKeysSchema
from tempest_common.webpush.schemas import (
    WebPushPayloadSchema as WebPushPayloadSchema,
)
from tempest_common.webpush.schemas import (
    WebPushSubscriptionSchema as WebPushSubscriptionSchema,
)

__all__: list[str] = [
    "WebPushActionSchema",
    "WebPushConfigurationError",
    "WebPushDispatcher",
    "WebPushEndpointRefusedError",
    "WebPushError",
    "WebPushGoneError",
    "WebPushKeysSchema",
    "WebPushPayloadSchema",
    "WebPushSubscriptionSchema",
]
