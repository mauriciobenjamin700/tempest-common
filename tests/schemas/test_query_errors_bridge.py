"""The listing and search refusals go through ``make_error``, never ``raise X``.

``tempest-fastapi-sdk`` re-exports these schemas and registers its own
classes (``OrderByNotAllowedException``, ``ValidationException``) for the
framework-free ones, so its FastAPI users keep receiving today's exception.
That only works if the schema builds the error through
:func:`tempest_common.errors.make_error`. Without a registration the
framework-free class comes back; with one, the replacement does, with
``code``, ``details`` and ``message`` preserved.

The replacements below sit on the fake ``HTTPException`` chain of
``tests/errors/test_http_bridge.py`` (constructors read from ``fastapi``
0.166.0 / ``starlette`` 1.10.0), where ``TempestError.__init__`` never runs.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from tempest_common.errors import (
    InvalidInputError,
    TempestError,
    factories,
    make_error,
    register_error_class,
)
from tempest_common.schemas import (
    BasePaginationFilterSchema,
    BaseSearchSchema,
    CursorPaginationFilterSchema,
    OrderByNotAllowedError,
)
from tests.errors.test_http_bridge import FakeHTTPException, FakeValidationException


class _Listing(BasePaginationFilterSchema):
    orderable_columns = frozenset({"created_at", "name"})


class _CursorListing(CursorPaginationFilterSchema):
    orderable_columns = frozenset({"created_at"})


class _Search(BaseSearchSchema):
    searchable_columns = frozenset({"name", "sku"})


class FakeOrderByNotAllowedException(  # noqa: N818
    FakeValidationException, OrderByNotAllowedError
):
    """The shape the SDK's ``OrderByNotAllowedException`` registers with.

    ``make_error`` builds the replacement as ``cls(message, code=...,
    details=...)``; the web side's ``__init__`` runs and
    ``TempestError.__init__`` does not, so this class sets ``order_by``
    itself.
    """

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
        """Build through the fake ``AppException`` and keep ``order_by``.

        Args:
            message (str | None): Message from ``make_error``.
            code (str | None): Code from ``make_error``.
            details (dict[str, Any] | None): Details from ``make_error``.
        """
        FakeValidationException.__init__(self, message, code=code, details=details)
        self.order_by = str(self.details.get("order_by", ""))


class FakeSDKValidationException(  # noqa: N818
    FakeValidationException, InvalidInputError
):
    """The SDK's ``ValidationException``: also an ``InvalidInputError``."""


@pytest.fixture(autouse=True)
def isolated_registry() -> Iterator[None]:
    """Leave the process-wide class registry as each test found it."""
    classes = dict(factories._CLASS_FACTORIES)
    yield
    factories._CLASS_FACTORIES.clear()
    factories._CLASS_FACTORIES.update(classes)


class TestWithoutRegistration:
    def test_make_error_returns_the_framework_free_class(self) -> None:
        error = make_error(OrderByNotAllowedError, details={"order_by": "x"})
        assert type(error) is OrderByNotAllowedError
        assert error.order_by == "x"
        assert error.status_code == 422

    def test_the_offset_listing_raises_the_framework_free_class(self) -> None:
        with pytest.raises(OrderByNotAllowedError) as caught:
            _Listing(order_by="wallet")
        assert type(caught.value) is OrderByNotAllowedError
        assert isinstance(caught.value, InvalidInputError)
        assert isinstance(caught.value, TempestError)

    def test_the_cursor_listing_raises_the_framework_free_class(self) -> None:
        with pytest.raises(OrderByNotAllowedError) as caught:
            _CursorListing(order_by="wallet")
        assert type(caught.value) is OrderByNotAllowedError
        assert caught.value.details == {"order_by": "wallet", "allowed": ["created_at"]}

    def test_the_search_raises_the_category(self) -> None:
        with pytest.raises(InvalidInputError) as caught:
            _Search(q="x", fields=["hashed_password"])
        assert type(caught.value) is InvalidInputError


class TestWithARegisteredReplacement:
    def test_the_listing_raises_the_replacement(self) -> None:
        register_error_class(OrderByNotAllowedError, FakeOrderByNotAllowedException)
        with pytest.raises(OrderByNotAllowedError) as caught:
            _Listing(order_by="wallet")
        error = caught.value
        assert type(error) is FakeOrderByNotAllowedException
        assert isinstance(error, FakeHTTPException)
        assert error.code == "ORDER_BY_NOT_ALLOWED"
        assert error.message == "Cannot order by this field"
        assert error.details == {
            "order_by": "wallet",
            "allowed": ["created_at", "name"],
        }
        assert error.order_by == "wallet"
        assert error.field == "order_by"
        assert error.status_code == 422
        assert error.detail == "Cannot order by this field"

    def test_the_cursor_listing_raises_the_replacement(self) -> None:
        register_error_class(OrderByNotAllowedError, FakeOrderByNotAllowedException)
        with pytest.raises(FakeOrderByNotAllowedException) as caught:
            _CursorListing(order_by="score")
        assert caught.value.details == {"order_by": "score", "allowed": ["created_at"]}

    def test_the_search_raises_the_category_replacement(self) -> None:
        register_error_class(InvalidInputError, FakeSDKValidationException)
        with pytest.raises(InvalidInputError) as caught:
            _Search(q="x", fields=["hashed_password"])
        error = caught.value
        assert type(error) is FakeSDKValidationException
        assert isinstance(error, FakeHTTPException)
        assert error.code == "VALIDATION_ERROR"
        assert error.message == "'hashed_password' is not a searchable column"
        assert error.details == {
            "field": "hashed_password",
            "allowed": ["name", "sku"],
        }
        assert error.status_code == 422

    def test_a_category_registration_does_not_capture_the_specific_class(
        self,
    ) -> None:
        """``InvalidInputError -> X`` leaves ``OrderByNotAllowedError`` alone.

        The SDK registers both; registering only the category must not turn
        an ``order_by`` refusal into a class its ``except`` does not catch.
        """
        register_error_class(InvalidInputError, FakeSDKValidationException)
        with pytest.raises(OrderByNotAllowedError) as caught:
            _Listing(order_by="wallet")
        assert type(caught.value) is OrderByNotAllowedError
