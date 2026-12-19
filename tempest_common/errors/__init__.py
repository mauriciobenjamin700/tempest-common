"""Framework-free errors: the category family, its translation point, and
the ``ValueError`` that carries a localizable code.

:class:`TempestError` and its category subclasses (:class:`InvalidInputError`
``422``, :class:`NotFoundError` ``404``...) are what code without a web
framework raises, built through :func:`make_error`. A web layer registers
its own classes (:func:`register_error_class`) or factories
(:func:`register_error_factory`) once per process, so its users keep their
framework's exception; a Django project catches the classes here.

:class:`ValidationValueError` is the ``ValueError`` the BR validators of
:mod:`tempest_common.br` raise, so a validation handler can translate the
message by ``code`` instead of by English phrase.
"""

from tempest_common.errors.base import DEFAULT_ERRORS as DEFAULT_ERRORS
from tempest_common.errors.base import ConflictError as ConflictError
from tempest_common.errors.base import ErrorKindEnum as ErrorKindEnum
from tempest_common.errors.base import ForbiddenError as ForbiddenError
from tempest_common.errors.base import InvalidInputError as InvalidInputError
from tempest_common.errors.base import NotFoundError as NotFoundError
from tempest_common.errors.base import PayloadTooLargeError as PayloadTooLargeError
from tempest_common.errors.base import TempestError as TempestError
from tempest_common.errors.base import TooManyRequestsError as TooManyRequestsError
from tempest_common.errors.base import UnauthorizedError as UnauthorizedError
from tempest_common.errors.factories import ErrorFactory as ErrorFactory
from tempest_common.errors.factories import make_error as make_error
from tempest_common.errors.factories import (
    register_error_class as register_error_class,
)
from tempest_common.errors.factories import (
    register_error_factory as register_error_factory,
)
from tempest_common.errors.value_errors import (
    ValidationValueError as ValidationValueError,
)

__all__: list[str] = [
    "DEFAULT_ERRORS",
    "ConflictError",
    "ErrorFactory",
    "ErrorKindEnum",
    "ForbiddenError",
    "InvalidInputError",
    "NotFoundError",
    "PayloadTooLargeError",
    "TempestError",
    "TooManyRequestsError",
    "UnauthorizedError",
    "ValidationValueError",
    "make_error",
    "register_error_class",
    "register_error_factory",
]
