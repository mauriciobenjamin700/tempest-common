"""How ``@requires`` decides which parameter and which return is the user.

With no registered user type, resolution falls back to the parameter names
of ``USER_PARAM_NAMES`` and every guard return but a ``bool`` is accepted; a
registered type adds resolution by annotation and the non-user return
warning.
"""

from __future__ import annotations

import warnings
from typing import Any

import pytest

from tempest_common.authz import (
    USER_PARAM_NAMES,
    GuardContractWarning,
    TempestPermissionError,
    guarded_user_param,
    register_user_type,
    requires,
)


class Account:
    """A user class some tests register."""


class AdminAccount(Account):
    """A subclass, recognized through its registered base."""


def passthrough(user: Any) -> Any:
    """Return the user unchanged.

    Args:
        user (Any): The current user.

    Returns:
        Any: The same user.
    """
    return user


def predicate(user: Any) -> bool:
    """Return a boolean, the classic contract break.

    Args:
        user (Any): The current user.

    Returns:
        bool: Always ``False``.
    """
    return False


class TestWithoutARegisteredType:
    def test_the_annotation_alone_does_not_resolve(self) -> None:
        with pytest.raises(TempestPermissionError, match="register_user_type"):

            @requires(passthrough)
            def handler(account: Account) -> None: ...

    @pytest.mark.parametrize("name", sorted(USER_PARAM_NAMES))
    def test_the_name_fallback_resolves(self, name: str) -> None:
        namespace: dict[str, Any] = {}
        exec(f"def handler({name}: object) -> None: ...", namespace)
        decorated = requires(passthrough)(namespace["handler"])
        assert guarded_user_param(decorated) == name

    def test_a_bool_return_still_warns_and_is_ignored(self) -> None:
        @requires(predicate)
        def handler(user: Account) -> Account:
            return user

        account = Account()
        with pytest.warns(GuardContractWarning, match="returned bool"):
            assert handler(account) is account

    def test_any_other_return_replaces_the_user(self) -> None:
        replacement = object()

        def swap(user: Account) -> object:
            return replacement

        @requires(swap)
        def handler(user: Account) -> object:
            return user

        with warnings.catch_warnings():
            warnings.simplefilter("error", GuardContractWarning)
            assert handler(Account()) is replacement


class TestWithARegisteredType:
    @pytest.fixture(autouse=True)
    def registered(self) -> None:
        """Register :class:`Account`; the conftest restores the registry."""
        register_user_type(Account)

    def test_a_subclass_annotation_resolves_under_any_name(self) -> None:
        @requires(passthrough)
        def handler(order_id: int, buyer: AdminAccount) -> None: ...

        assert guarded_user_param(handler) == "buyer"

    def test_an_optional_annotation_resolves(self) -> None:
        @requires(passthrough)
        def handler(buyer: Account | None) -> None: ...

        assert guarded_user_param(handler) == "buyer"

    def test_a_non_user_return_warns(self) -> None:
        @requires(predicate)
        def handler(user: Account) -> Account:
            return user

        account = Account()
        with pytest.warns(GuardContractWarning, match="returned bool"):
            assert handler(account) is account

    def test_a_user_return_replaces_the_user(self) -> None:
        replacement = AdminAccount()

        def swap(user: Account) -> Account:
            return replacement

        @requires(swap)
        def handler(user: Account) -> Account:
            return user

        assert handler(Account()) is replacement

    def test_registering_twice_is_a_no_op(self) -> None:
        from tempest_common.authz.requires import _USER_TYPES

        register_user_type(Account)
        assert _USER_TYPES.count(Account) == 1

    def test_a_non_class_is_refused(self) -> None:
        with pytest.raises(TypeError, match="is not a class"):
            register_user_type(Account())  # type: ignore[arg-type]
