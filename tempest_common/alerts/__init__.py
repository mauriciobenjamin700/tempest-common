"""Tell somebody that something critical failed, once per defect.

Two pieces, each replaceable:

* :class:`AlertNotifier` decides whether an alert goes out: one delivery per
  fingerprint per window, a ceiling per source per window, never raising.
* :class:`EmailAlertChannel` delivers it as plain text through any
  :class:`AdminMailer`. Another :class:`AlertChannel` (push, a chat webhook)
  plugs in the same place.

Who receives comes from an :class:`AlertRecipientsProvider`. The builders that
turn an HTTP ``5xx`` or an app crash report into an :class:`AlertSchema`, and
the recipients read from a user table, live in ``tempest-fastapi-sdk``.
"""

from tempest_common.alerts.channels import EmailAlertChannel as EmailAlertChannel
from tempest_common.alerts.notifier import (
    DEFAULT_ALERT_MAX_TRACKED_KEYS as DEFAULT_ALERT_MAX_TRACKED_KEYS,
)
from tempest_common.alerts.notifier import (
    SUPPRESSED_COUNT_TTL_SECONDS as SUPPRESSED_COUNT_TTL_SECONDS,
)
from tempest_common.alerts.notifier import AlertNotifier as AlertNotifier
from tempest_common.alerts.protocols import AdminMailer as AdminMailer
from tempest_common.alerts.protocols import AlertChannel as AlertChannel
from tempest_common.alerts.protocols import (
    AlertRecipientsProvider as AlertRecipientsProvider,
)
from tempest_common.alerts.schemas import AlertSchema as AlertSchema
from tempest_common.alerts.schemas import AlertSourceEnum as AlertSourceEnum
from tempest_common.alerts.vocabulary import (
    DEFAULT_ALERT_MAX_PER_WINDOW as DEFAULT_ALERT_MAX_PER_WINDOW,
)
from tempest_common.alerts.vocabulary import (
    DEFAULT_ALERT_SUBJECT_PREFIX as DEFAULT_ALERT_SUBJECT_PREFIX,
)
from tempest_common.alerts.vocabulary import (
    DEFAULT_ALERT_WINDOW_SECONDS as DEFAULT_ALERT_WINDOW_SECONDS,
)
from tempest_common.alerts.vocabulary import (
    AppErrorSeverityEnum as AppErrorSeverityEnum,
)

__all__: list[str] = [
    "DEFAULT_ALERT_MAX_PER_WINDOW",
    "DEFAULT_ALERT_MAX_TRACKED_KEYS",
    "DEFAULT_ALERT_SUBJECT_PREFIX",
    "DEFAULT_ALERT_WINDOW_SECONDS",
    "SUPPRESSED_COUNT_TTL_SECONDS",
    "AdminMailer",
    "AlertChannel",
    "AlertNotifier",
    "AlertRecipientsProvider",
    "AlertSchema",
    "AlertSourceEnum",
    "AppErrorSeverityEnum",
    "EmailAlertChannel",
]
