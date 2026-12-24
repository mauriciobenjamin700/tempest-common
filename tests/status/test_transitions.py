"""Tests for :class:`tempest_common.status.StatusTransitions`."""

from __future__ import annotations

from collections.abc import Iterator
from enum import Enum, IntEnum
from typing import Any

import pytest

from tempest_common.enums import BaseStrEnum
from tempest_common.errors import ConflictError, factories, register_error_class
from tempest_common.status import InvalidStatusTransitionError, StatusTransitions


class OrderStatusEnum(BaseStrEnum):
    """Statuses of an order."""

    PENDING = "pending"
    PAID = "paid"
    SHIPPED = "shipped"
    CANCELED = "canceled"


class OrderStatusError(ConflictError):
    """The refused change, in the words of the domain."""

    message: str = "The order cannot change to this status"
    code: str = "ORDER_STATUS"


TABLE: dict[OrderStatusEnum, set[OrderStatusEnum]] = {
    OrderStatusEnum.PENDING: {OrderStatusEnum.CANCELED, OrderStatusEnum.PAID},
    OrderStatusEnum.PAID: {OrderStatusEnum.SHIPPED},
}
FLOW: StatusTransitions[OrderStatusEnum] = StatusTransitions(TABLE)


@pytest.fixture(autouse=True)
def isolated_registry() -> Iterator[None]:
    """Leave the error registry as each test found it."""
    classes = dict(factories._CLASS_FACTORIES)
    yield
    factories._CLASS_FACTORIES.clear()
    factories._CLASS_FACTORIES.update(classes)


class TestEnsure:
    """The check a service calls before writing."""

    @pytest.mark.parametrize("current", [OrderStatusEnum.PENDING, "pending"])
    @pytest.mark.parametrize("target", [OrderStatusEnum.PAID, "paid"])
    def test_an_allowed_change_returns_the_member(
        self, current: OrderStatusEnum | str, target: OrderStatusEnum | str
    ) -> None:
        assert FLOW.ensure(current, target) is OrderStatusEnum.PAID

    def test_a_refused_change_is_a_conflict_with_the_way_out(self) -> None:
        with pytest.raises(InvalidStatusTransitionError) as caught:
            FLOW.ensure("pending", OrderStatusEnum.SHIPPED)
        assert isinstance(caught.value, ConflictError)
        assert (caught.value.status_code, caught.value.code) == (
            409,
            "INVALID_STATUS_TRANSITION",
        )
        assert caught.value.details == {
            "current": "pending",
            "target": "shipped",
            "allowed": ["paid", "canceled"],
        }

    def test_repeating_a_status_is_refused_unless_listed(self) -> None:
        with pytest.raises(InvalidStatusTransitionError):
            FLOW.ensure("paid", "paid")
        repeatable = StatusTransitions(
            {OrderStatusEnum.PAID: [OrderStatusEnum.PAID, OrderStatusEnum.SHIPPED]}
        )
        assert repeatable.ensure("paid", "paid") is OrderStatusEnum.PAID

    @pytest.mark.parametrize(
        ("current", "target"), [("lost", "paid"), ("pending", "lost")]
    )
    def test_a_value_out_of_the_enum_is_a_value_error(
        self, current: str, target: str
    ) -> None:
        with pytest.raises(ValueError, match="lost"):
            FLOW.ensure(current, target)


class TestException:
    """Which exception a refused change raises."""

    def test_a_domain_class_keeps_its_message_and_code(self) -> None:
        flow = StatusTransitions(TABLE, exception=OrderStatusError)
        with pytest.raises(OrderStatusError) as caught:
            flow.ensure("shipped", "paid")
        assert caught.value.message == "The order cannot change to this status"
        assert caught.value.code == "ORDER_STATUS"
        assert caught.value.details["allowed"] == []

    def test_a_registered_subclass_comes_back(self) -> None:
        class WebOrderStatusError(OrderStatusError):
            """What a web layer registers."""

        register_error_class(OrderStatusError, WebOrderStatusError)
        flow = StatusTransitions(TABLE, exception=OrderStatusError)
        with pytest.raises(WebOrderStatusError):
            flow.ensure("shipped", "paid")

    def test_a_class_outside_the_family_uses_the_same_constructor(self) -> None:
        class WebError(Exception):
            """The shape of ``tempest-fastapi-sdk``'s ``AppException``."""

            message: str = "Refused by the web layer"

            def __init__(
                self,
                message: str | None = None,
                *,
                code: str | None = None,
                details: dict[str, Any] | None = None,
            ) -> None:
                super().__init__(message)
                self.code: str = code or "WEB"
                self.details: dict[str, Any] = details or {}

        flow = StatusTransitions(TABLE, exception=WebError)
        with pytest.raises(WebError, match="Refused by the web layer") as caught:
            flow.ensure("shipped", "paid")
        assert caught.value.code == "WEB"
        assert caught.value.details["current"] == "shipped"

    def test_a_function_builds_the_exception(self) -> None:
        def build(
            message: str, /, *, code: str | None, details: dict[str, Any]
        ) -> BaseException:
            return LookupError(message, details["target"])

        flow = StatusTransitions(TABLE, exception=build)
        with pytest.raises(LookupError) as caught:
            flow.ensure("shipped", "paid")
        assert caught.value.args == (InvalidStatusTransitionError.message, "paid")


class TestQuestions:
    """What an API asks to draw the screen."""

    def test_allows(self) -> None:
        assert FLOW.allows("pending", "paid")
        assert not FLOW.allows("paid", "pending")

    def test_allowed_from_follows_the_enum_order(self) -> None:
        assert FLOW.allowed_from("pending") == [
            OrderStatusEnum.PAID,
            OrderStatusEnum.CANCELED,
        ]
        assert FLOW.allowed_from(OrderStatusEnum.CANCELED) == []

    def test_is_terminal(self) -> None:
        terminal = [status for status in OrderStatusEnum if FLOW.is_terminal(status)]
        assert terminal == [OrderStatusEnum.SHIPPED, OrderStatusEnum.CANCELED]

    def test_a_status_that_only_repeats_is_terminal(self) -> None:
        flow = StatusTransitions({OrderStatusEnum.PAID: {OrderStatusEnum.PAID}})
        assert flow.is_terminal("paid")
        assert flow.allowed_from("paid") == [OrderStatusEnum.PAID]

    def test_an_integer_status_works(self) -> None:
        class Step(IntEnum):
            """Steps stored as numbers."""

            OPEN = 1
            DONE = 2

        flow = StatusTransitions({Step.OPEN: {Step.DONE}})
        assert flow.ensure(1, 2) is Step.DONE


class TestTable:
    """A wrong table fails when it is built."""

    def test_an_empty_table_is_refused(self) -> None:
        empty: dict[OrderStatusEnum, set[OrderStatusEnum]] = {}
        with pytest.raises(ValueError, match="at least one status"):
            StatusTransitions(empty)

    def test_two_enums_are_refused(self) -> None:
        class Other(Enum):
            """Another enum."""

            PAID = "paid"

        mixed: dict[Enum, set[Enum]] = {OrderStatusEnum.PENDING: {Other.PAID}}
        with pytest.raises(TypeError, match="OrderStatusEnum"):
            StatusTransitions(mixed)

    def test_text_is_refused(self) -> None:
        table: Any = {"pending": {"paid"}}
        with pytest.raises(TypeError, match="not an enum member"):
            StatusTransitions(table)

    def test_a_forgotten_set_is_refused(self) -> None:
        table: Any = {OrderStatusEnum.PENDING: OrderStatusEnum.PAID}
        with pytest.raises(TypeError, match="OrderStatusEnum"):
            StatusTransitions(table)

    def test_changing_the_source_does_not_change_the_flow(self) -> None:
        table = {OrderStatusEnum.PENDING: {OrderStatusEnum.PAID}}
        flow = StatusTransitions(table)
        table[OrderStatusEnum.PENDING].clear()
        assert flow.allows("pending", "paid")
