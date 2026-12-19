"""Exceptions that carry a stable, localizable code.

:class:`ValidationValueError` is the ``ValueError`` the BR validators of
:mod:`tempest_common.br` raise, so a validation handler can translate the
message by ``code`` instead of by English phrase.
"""

from tempest_common.errors.value_errors import (
    ValidationValueError as ValidationValueError,
)

__all__: list[str] = [
    "ValidationValueError",
]
