"""What an alert carries from the place that failed to the channel."""

from __future__ import annotations

from datetime import datetime

from pydantic import ConfigDict, Field

from tempest_common.enums import BaseStrEnum
from tempest_common.schemas import BaseSchema
from tempest_common.utils import utcnow


class AlertSourceEnum(BaseStrEnum):
    """Where a critical failure came from.

    Attributes:
        API_SERVER_ERROR (str): A ``5xx`` the API answered.
        APP_ERROR (str): A crash report the client application sent.
        TASK_FAILURE (str): A background task that failed terminally (no
            retry left).
        CONSUMER_FAILURE (str): A queue consumer that failed terminally.
    """

    API_SERVER_ERROR = "api_server_error"
    APP_ERROR = "app_error"
    TASK_FAILURE = "task_failure"
    CONSUMER_FAILURE = "consumer_failure"


class AlertSchema(BaseSchema):
    """One critical failure, already redacted, ready for a channel.

    Nothing here is redacted by the schema itself: whoever builds one
    decides what goes in, and passes a free-text message through
    :meth:`RedactionPolicy.redact_text
    <tempest_common.redaction.RedactionPolicy.redact_text>` first.

    Attributes:
        source (AlertSourceEnum): Where it came from.
        fingerprint (str): Deduplication key. Two alerts with the same
            fingerprint inside one window produce one delivery.
        title (str): One line, used as the e-mail subject.
        summary (str): The redacted error message.
        details (dict[str, str]): Labelled context lines (route, status,
            request id, report id...).
        traceback (list[str]): ``file:line in function`` frames, innermost
            last; never source lines nor locals.
        environment (str | None): The deployment the failure happened in;
            filled from the notifier when ``None``.
        occurred_at (datetime): When the alert was built, UTC.
        suppressed (int): Occurrences of the same fingerprint that were
            not delivered since the previous delivery. Set by the
            notifier.
    """

    model_config = ConfigDict(frozen=True)

    source: AlertSourceEnum = Field(description="Where the failure came from.")
    fingerprint: str = Field(min_length=1, description="Deduplication key.")
    title: str = Field(description="One-line title.")
    summary: str = Field(description="Redacted error message.")
    details: dict[str, str] = Field(
        default_factory=dict, description="Labelled context lines."
    )
    traceback: list[str] = Field(
        default_factory=list, description="file:line in function frames."
    )
    environment: str | None = Field(
        default=None, description="Deployment the failure happened in."
    )
    occurred_at: datetime = Field(
        default_factory=utcnow, description="When the alert was built (UTC)."
    )
    suppressed: int = Field(
        default=0, ge=0, description="Occurrences not delivered since the last one."
    )


__all__: list[str] = ["AlertSchema", "AlertSourceEnum"]
