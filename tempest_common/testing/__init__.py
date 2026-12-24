"""Fakes for tests, built on the real classes they replace.

:class:`FakeEmailUtils` is an :class:`~tempest_common.email.EmailUtils` whose
messages land in an ``outbox`` list instead of an SMTP connection. It needs
the ``[email]`` extra, like the class it stands in for.
"""

from tempest_common.testing.email import FakeEmailUtils as FakeEmailUtils
from tempest_common.testing.email import SentEmail as SentEmail

__all__: list[str] = ["FakeEmailUtils", "SentEmail"]
