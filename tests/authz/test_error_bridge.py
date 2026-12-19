"""``check_permission`` and ``@requires`` raise what the web layer registered.

The module builds its denial with ``make_error(ForbiddenError, ...)``, never
``raise ForbiddenError(...)``. Without a registration that is the
framework-free class; with ``tempest_fastapi_sdk``'s arrangement (its
``ForbiddenException`` registered for ``ForbiddenError``, simulated with the
constructor copies of ``tests/errors/test_http_bridge.py``) it is the web
layer's class, with ``code``, ``message`` and ``details`` intact.
"""

from __future__ import annotations

import warnings

import pytest

from tempest_common.authz import (
    GuardContractWarning,
    PermissionRegistry,
    register_denial_type,
    requires,
)
from tempest_common.errors import (
    ForbiddenError,
    TempestError,
    make_error,
    register_error_class,
)
from tests.errors.test_http_bridge import FakeAppException, FakeHTTPException


class FakeForbiddenException(FakeAppException, ForbiddenError):  # noqa: N818
    """The SDK's ``ForbiddenException``: its exception first, the category second."""

    status_code: int = 403
    message: str = "Forbidden"
    code: str = "FORBIDDEN"


class User:
    """A user the default resolvers read: no admin flag, no permissions."""

    is_admin: bool = False
    permissions: tuple[str, ...] = ()


class TestCheckPermissionWithoutRegistration:
    async def test_it_raises_the_framework_free_class(self) -> None:
        with pytest.raises(ForbiddenError) as caught:
            await PermissionRegistry().check_permission(User(), "order.delete")
        assert type(caught.value) is ForbiddenError
        assert caught.value.code == "FORBIDDEN"
        assert caught.value.message == "Permission denied: order.delete"
        assert caught.value.status_code == 403

    async def test_the_message_override_is_kept(self) -> None:
        with pytest.raises(ForbiddenError, match="not yours"):
            await PermissionRegistry().check_permission(
                User(), "order.delete", message="not yours"
            )


class TestCheckPermissionWithTheSDKRegistered:
    @pytest.fixture(autouse=True)
    def registered(self) -> None:
        """Register the simulated SDK class, as the SDK does at import."""
        register_error_class(ForbiddenError, FakeForbiddenException)

    async def test_it_raises_the_registered_class(self) -> None:
        with pytest.raises(ForbiddenError) as caught:
            await PermissionRegistry().check_permission(User(), "order.delete")
        error = caught.value
        assert type(error) is FakeForbiddenException
        assert isinstance(error, FakeHTTPException)
        assert error.code == "FORBIDDEN"
        assert error.message == "Permission denied: order.delete"
        assert error.details == {}
        assert error.status_code == 403
        assert error.detail == "Permission denied: order.delete"


class TestRequiresPropagatesTheRegisteredClass:
    def test_a_guard_denial_reaches_the_caller_unchanged(self) -> None:
        register_error_class(ForbiddenError, FakeForbiddenException)

        def owner_only(user: User) -> User:
            raise make_error(
                ForbiddenError, "Not the owner", code="NOT_OWNER", details={"id": 7}
            )

        @requires(owner_only)
        def handler(user: User) -> str:
            return "ok"

        with warnings.catch_warnings():
            warnings.simplefilter("error", GuardContractWarning)
            with pytest.raises(FakeForbiddenException) as caught:
                handler(User())
        assert caught.value.code == "NOT_OWNER"
        assert caught.value.details == {"id": 7}
        assert caught.value.message == "Not the owner"


class TestDenialTypes:
    def test_an_unregistered_web_exception_warns(self) -> None:
        def guard(user: User) -> User:
            raise FakeAppException("nope")

        @requires(guard)
        def handler(user: User) -> str:
            return "ok"

        with (
            pytest.warns(GuardContractWarning, match="not a TempestError subclass"),
            pytest.raises(FakeAppException),
        ):
            handler(User())

    def test_a_registered_denial_type_does_not_warn(self) -> None:
        register_denial_type(FakeAppException)

        def guard(user: User) -> User:
            raise FakeAppException("nope")

        @requires(guard)
        def handler(user: User) -> str:
            return "ok"

        with warnings.catch_warnings():
            warnings.simplefilter("error", GuardContractWarning)
            with pytest.raises(FakeAppException):
                handler(User())

    def test_the_warning_names_the_registered_types_first(self) -> None:
        register_denial_type(FakeAppException)

        def guard(user: User) -> User:
            raise ValueError("nope")

        @requires(guard)
        def handler(user: User) -> str:
            return "ok"

        with (
            pytest.warns(
                GuardContractWarning,
                match="not a FakeAppException or TempestError subclass",
            ),
            pytest.raises(ValueError, match="nope"),
        ):
            handler(User())

    def test_registering_twice_is_a_no_op(self) -> None:
        from tempest_common.authz.requires import _DENIAL_TYPES

        register_denial_type(FakeAppException)
        register_denial_type(FakeAppException)
        assert _DENIAL_TYPES.count(FakeAppException) == 1

    def test_a_non_exception_is_refused(self) -> None:
        with pytest.raises(TypeError, match="not an exception class"):
            register_denial_type(int)  # type: ignore[arg-type]

    def test_tempest_error_is_always_a_denial(self) -> None:
        def guard(user: User) -> User:
            raise TempestError("plain")

        @requires(guard)
        def handler(user: User) -> str:
            return "ok"

        with warnings.catch_warnings():
            warnings.simplefilter("error", GuardContractWarning)
            with pytest.raises(TempestError):
                handler(User())
