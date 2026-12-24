"""Transactional e-mail over SMTP, without a web framework.

:class:`EmailUtils` sends one message (:meth:`~EmailUtils.send`), one message
to many recipients over a few connections (:meth:`~EmailUtils.send_many`) and
renders Jinja2 templates per locale (:meth:`~EmailUtils.render_template`).
It needs the ``[email]`` extra (``aiosmtplib`` and Jinja2), imported on first
use: importing this package does not import either.

:func:`register_bundled_templates` lets a package add default templates that
any mailer finds after its own ``template_dir``. For tests,
:class:`tempest_common.testing.FakeEmailUtils` keeps the messages in memory.
"""

from tempest_common.email.client import EmailUtils as EmailUtils
from tempest_common.email.errors import EmailDeliveryError as EmailDeliveryError
from tempest_common.email.models import (
    DEFAULT_BULK_BATCH_SIZE as DEFAULT_BULK_BATCH_SIZE,
)
from tempest_common.email.models import (
    DEFAULT_BULK_CONCURRENCY as DEFAULT_BULK_CONCURRENCY,
)
from tempest_common.email.models import BulkEmailReport as BulkEmailReport
from tempest_common.email.models import EmailAttachment as EmailAttachment
from tempest_common.email.models import FailedRecipient as FailedRecipient
from tempest_common.email.templates import (
    register_bundled_templates as register_bundled_templates,
)

__all__: list[str] = [
    "DEFAULT_BULK_BATCH_SIZE",
    "DEFAULT_BULK_CONCURRENCY",
    "BulkEmailReport",
    "EmailAttachment",
    "EmailDeliveryError",
    "EmailUtils",
    "FailedRecipient",
    "register_bundled_templates",
]
