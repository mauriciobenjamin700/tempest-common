"""The framework-free error family: one base, one class per HTTP category.

:class:`TempestError` carries what a web layer's exception needs -- a
message, a stable machine ``code`` and free-form ``details`` -- without
inheriting from any framework's exception. Each category subclass names its
:class:`ErrorKindEnum` and the HTTP status it maps to, with the ``code``
and default message ``tempest-fastapi-sdk`` 1.3.1 uses for the same
category (``ValidationException`` is ``VALIDATION_ERROR``,
``NotFoundException`` is ``NOT_FOUND``...).

Code in this package (and in ``tempest-agents``) does not raise these
classes directly: it builds them through
:func:`tempest_common.errors.make_error`, which lets a web layer register
its own subclass. See :mod:`tempest_common.errors.factories`.
"""

from __future__ import annotations

from typing import Any, ClassVar

from tempest_common.enums import BaseStrEnum


class ErrorKindEnum(BaseStrEnum):
    """Category of a framework-free error; a key of the factory registry.

    The first four values are the ones ``tempest-agents`` published, with
    the same strings, so its ``ErrorKindEnum`` can become this one.

    Attributes:
        INVALID_INPUT: The caller's input breaks a rule (HTTP ``422``).
        NOT_FOUND: A named resource does not exist (HTTP ``404``).
        FORBIDDEN: The caller may not do this (HTTP ``403``).
        PAYLOAD_TOO_LARGE: The input is larger than accepted (HTTP ``413``).
        UNAUTHORIZED: The caller is not authenticated (HTTP ``401``).
        CONFLICT: The write collides with existing state (HTTP ``409``).
        TOO_MANY_REQUESTS: The caller exceeded a rate limit (HTTP ``429``).
    """

    INVALID_INPUT = "invalid_input"
    NOT_FOUND = "not_found"
    FORBIDDEN = "forbidden"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    UNAUTHORIZED = "unauthorized"
    CONFLICT = "conflict"
    TOO_MANY_REQUESTS = "too_many_requests"


class TempestError(Exception):
    """Base of every error the Tempest packages raise without a framework.

    The attribute names and types are the ones ``tempest-fastapi-sdk``'s
    ``AppException`` declares (``message``, ``code``, ``status_code``,
    ``details``), so a class inheriting from both type-checks and keeps a
    single value for each. ``status_code`` is informational: nothing in
    this package reads it; a Django view can answer with it.

    Class attributes (defaults the constructor falls back to):
        kind (ErrorKindEnum): The category, declared by each category
            subclass and inherited by the specific ones; the base itself
            has none.
        message (str): Default human-readable message.
        code (str): Stable, machine-readable identifier.
        status_code (int): The HTTP status the category maps to.

    Attributes:
        message (str): The message passed in, or the class default.
        code (str): The ``code`` passed in, or the class default.
        details (dict[str, Any]): Context attached by the raise site.
    """

    kind: ClassVar[ErrorKindEnum]
    message: str = "Internal server error"
    code: str = "INTERNAL_SERVER_ERROR"
    status_code: int = 500

    def __init__(
        self,
        message: str | None = None,
        /,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the error.

        Args:
            message (str | None): Human-readable explanation; ``None``
                keeps the class-level ``message``.
            code (str | None): Override the class-level ``code`` on this
                instance only.
            details (dict[str, Any] | None): Context for the caller,
                copied so the raise site's dict can change afterwards.
        """
        cls = type(self)
        self.message = message if message is not None else cls.message
        self.code = code if code is not None else cls.code
        self.details: dict[str, Any] = dict(details or {})
        super().__init__(self.message)


class InvalidInputError(TempestError):
    """The input breaks a rule beyond its schema (category ``422``)."""

    kind: ClassVar[ErrorKindEnum] = ErrorKindEnum.INVALID_INPUT
    message: str = "Validation error"
    code: str = "VALIDATION_ERROR"
    status_code: int = 422


class NotFoundError(TempestError):
    """A single named resource does not exist (category ``404``).

    Never for a collection: an empty listing is ``[]``, not an error.
    """

    kind: ClassVar[ErrorKindEnum] = ErrorKindEnum.NOT_FOUND
    message: str = "Resource not found"
    code: str = "NOT_FOUND"
    status_code: int = 404


class ForbiddenError(TempestError):
    """The caller is known but may not do this (category ``403``)."""

    kind: ClassVar[ErrorKindEnum] = ErrorKindEnum.FORBIDDEN
    message: str = "Forbidden"
    code: str = "FORBIDDEN"
    status_code: int = 403


class PayloadTooLargeError(TempestError):
    """The input is larger than accepted (category ``413``)."""

    kind: ClassVar[ErrorKindEnum] = ErrorKindEnum.PAYLOAD_TOO_LARGE
    message: str = "File too large"
    code: str = "FILE_TOO_LARGE"
    status_code: int = 413


class UnauthorizedError(TempestError):
    """The caller is not authenticated (category ``401``).

    Missing, invalid or expired credentials. For "authenticated but not
    allowed", use :class:`ForbiddenError`.
    """

    kind: ClassVar[ErrorKindEnum] = ErrorKindEnum.UNAUTHORIZED
    message: str = "Unauthorized"
    code: str = "UNAUTHORIZED"
    status_code: int = 401


class ConflictError(TempestError):
    """The write would violate a uniqueness or state rule (category ``409``)."""

    kind: ClassVar[ErrorKindEnum] = ErrorKindEnum.CONFLICT
    message: str = "Resource conflict"
    code: str = "CONFLICT"
    status_code: int = 409


class TooManyRequestsError(TempestError):
    """The caller exceeded a rate limit or attempt budget (category ``429``).

    Besides :class:`TempestError`'s constructor it takes the keyword form
    ``tempest-fastapi-sdk``'s ``TooManyRequestsException`` takes,
    ``(message=..., retry_after_seconds=...)``, which is how
    :class:`~tempest_common.security.AttemptThrottle` builds a class passed as
    ``exception=``.

    Attributes:
        retry_after_seconds (int | None): The cooldown in seconds, read from
            ``details["retry_after_seconds"]`` when it is an integer, else
            ``None``.
    """

    kind: ClassVar[ErrorKindEnum] = ErrorKindEnum.TOO_MANY_REQUESTS
    message: str = "Too many requests"
    code: str = "TOO_MANY_REQUESTS"
    status_code: int = 429

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        """Initialize the error, with an optional cooldown.

        Args:
            message (str | None): Human-readable explanation; ``None``
                keeps the class-level ``message``. Also accepted by keyword.
            code (str | None): Override the class-level ``code`` on this
                instance only.
            details (dict[str, Any] | None): Context for the caller, copied.
            retry_after_seconds (int | None): The cooldown in seconds. When
                given, it is stored in ``details["retry_after_seconds"]``
                unless ``details`` already carries that key.
        """
        context: dict[str, Any] = dict(details or {})
        if retry_after_seconds is not None:
            context.setdefault("retry_after_seconds", retry_after_seconds)
        super().__init__(message, code=code, details=context)
        stored: object = self.details.get("retry_after_seconds")
        self.retry_after_seconds: int | None = (
            stored if isinstance(stored, int) and not isinstance(stored, bool) else None
        )


DEFAULT_ERRORS: dict[ErrorKindEnum, type[TempestError]] = {
    ErrorKindEnum.INVALID_INPUT: InvalidInputError,
    ErrorKindEnum.NOT_FOUND: NotFoundError,
    ErrorKindEnum.FORBIDDEN: ForbiddenError,
    ErrorKindEnum.PAYLOAD_TOO_LARGE: PayloadTooLargeError,
    ErrorKindEnum.UNAUTHORIZED: UnauthorizedError,
    ErrorKindEnum.CONFLICT: ConflictError,
    ErrorKindEnum.TOO_MANY_REQUESTS: TooManyRequestsError,
}
"""The category class of each kind, built when nothing is registered."""


__all__: list[str] = [
    "DEFAULT_ERRORS",
    "ConflictError",
    "ErrorKindEnum",
    "ForbiddenError",
    "InvalidInputError",
    "NotFoundError",
    "PayloadTooLargeError",
    "TempestError",
    "TooManyRequestsError",
    "UnauthorizedError",
]
