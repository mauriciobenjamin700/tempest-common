"""Framework-free errors the listing and search schemas raise.

Copied from the exceptions ``tempest_fastapi_sdk.schemas.pagination`` raises,
with the same ``code`` and default message and the ``Error`` suffix instead of
``Exception``. The schemas never raise these classes directly: they build them
through :func:`tempest_common.errors.make_error`, so a web layer that
registered a subclass (``register_error_class(OrderByNotAllowedError,
...)``) gets its own exception back, ``code`` and ``details`` included.

The module lives beside :mod:`tempest_common.schemas.errors`, which holds the
error *response body* (:class:`~tempest_common.schemas.ErrorResponseSchema`),
not exceptions.
"""

from __future__ import annotations

from typing import Any

from tempest_common.errors.base import InvalidInputError


class OrderByNotAllowedError(InvalidInputError):
    """Raised when ``order_by`` names a column the listing does not sort by.

    Sorting is an oracle. A caller who controls one row learns another
    row's value by binary search over where their own row lands, and a
    caller who controls nothing still ranks every row by the column --
    ordering users by ``wallet`` or ``hashed_password`` leaks both.

    ``details["order_by"]`` is the rejected value and ``details["allowed"]``
    carries **only** the set the listing declared, sorted; the key is absent
    when no set was declared. ``tempest-fastapi-sdk`` raises
    ``OrderByNotAllowedException`` (``code="ORDER_BY_NOT_ALLOWED"``) for the
    same refusal.

    Class attributes:
        message (str): ``"Cannot order by this field"``.
        code (str): ``"ORDER_BY_NOT_ALLOWED"``.
        field (str | None): The input the failure is about,
            ``"order_by"``, the value ``tempest-fastapi-sdk``'s
            ``AppException.field`` carries for this refusal.

    Attributes:
        order_by (str): The rejected value, read from
            ``details["order_by"]`` (``""`` when absent).
    """

    message: str = "Cannot order by this field"
    code: str = "ORDER_BY_NOT_ALLOWED"
    field: str | None = "order_by"

    def __init__(
        self,
        message: str | None = None,
        /,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the refusal with the constructor ``make_error`` calls.

        Args:
            message (str | None): Human-readable explanation; ``None``
                keeps the class-level ``message``.
            code (str | None): Override the class-level ``code`` on this
                instance only.
            details (dict[str, Any] | None): Context, with the rejected
                value under ``"order_by"``.
        """
        super().__init__(message, code=code, details=details)
        self.order_by: str = str(self.details.get("order_by", ""))


__all__: list[str] = ["OrderByNotAllowedError"]
