"""``tempest_common.errors``: the category family and both registries.

The kind-keyed half is ported from ``tempest-agents``'
``tests/errors/test_errors.py`` (without its ``load_audio`` raise sites,
which stay there); the class-keyed half is new in 0.3.0.
"""

from __future__ import annotations

from typing import Any

import pytest

from tempest_common.errors import (
    DEFAULT_ERRORS,
    ConflictError,
    ErrorKindEnum,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
    PayloadTooLargeError,
    TempestError,
    TooManyRequestsError,
    UnauthorizedError,
    make_error,
    register_error_class,
    register_error_factory,
)


class WebError(Exception):
    """Stand-in for a web layer's exception (``AppException`` shape)."""

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        status_code: int | None = None,
    ) -> None:
        """Store what the factory received.

        Args:
            message (str | None): The message.
            code (str | None): The code, ``None`` for the class default.
            details (dict[str, Any] | None): The context.
            status_code (int | None): Unused; mirrors ``AppException``.
        """
        super().__init__(message)
        self.message = message
        self.code = code if code is not None else "WEB_DEFAULT"
        self.details = details or {}
        self.status_code = status_code or 422


class PasswordTooLongError(InvalidInputError):
    """A specific class, the shape the 0.4.0 modules will raise."""

    code: str = "PASSWORD_TOO_LONG"
    message: str = "Password is too long"


class WebPasswordTooLongError(PasswordTooLongError):
    """A web layer's replacement for :class:`PasswordTooLongError`."""


CATEGORIES: list[tuple[ErrorKindEnum, type[TempestError], str, int]] = [
    (ErrorKindEnum.INVALID_INPUT, InvalidInputError, "VALIDATION_ERROR", 422),
    (ErrorKindEnum.NOT_FOUND, NotFoundError, "NOT_FOUND", 404),
    (ErrorKindEnum.FORBIDDEN, ForbiddenError, "FORBIDDEN", 403),
    (ErrorKindEnum.PAYLOAD_TOO_LARGE, PayloadTooLargeError, "FILE_TOO_LARGE", 413),
    (ErrorKindEnum.UNAUTHORIZED, UnauthorizedError, "UNAUTHORIZED", 401),
    (ErrorKindEnum.CONFLICT, ConflictError, "CONFLICT", 409),
    (ErrorKindEnum.TOO_MANY_REQUESTS, TooManyRequestsError, "TOO_MANY_REQUESTS", 429),
]


class TestTheFamily:
    @pytest.mark.parametrize(("kind", "cls", "code", "status"), CATEGORIES)
    def test_each_category_matches_the_sdk(
        self, kind: ErrorKindEnum, cls: type[TempestError], code: str, status: int
    ) -> None:
        assert (cls.kind, cls.code, cls.status_code) == (kind, code, status)

    def test_the_agents_kind_values_are_unchanged(self) -> None:
        """``tempest-agents`` published these four strings."""
        assert [kind.value for kind in list(ErrorKindEnum)[:4]] == [
            "invalid_input",
            "not_found",
            "forbidden",
            "payload_too_large",
        ]

    def test_defaults_fill_message_and_code(self) -> None:
        error = NotFoundError()
        assert (error.message, error.code, error.details) == (
            "Resource not found",
            "NOT_FOUND",
            {},
        )
        assert str(error) == "Resource not found"

    def test_the_base_is_a_plain_exception(self) -> None:
        error = TempestError("boom", code="X", details={"a": 1})
        assert isinstance(error, Exception)
        assert (error.message, error.code, error.status_code) == ("boom", "X", 500)


class TestWithoutRegistration:
    @pytest.mark.parametrize(("kind", "cls", "code", "status"), CATEGORIES)
    def test_the_category_error_is_built(
        self, kind: ErrorKindEnum, cls: type[TempestError], code: str, status: int
    ) -> None:
        error = make_error(kind, "nope", details={"field": "x"})
        assert type(error) is cls
        assert isinstance(error, TempestError)
        assert error.kind is kind
        assert (error.message, error.code, error.details) == (
            "nope",
            code,
            {"field": "x"},
        )
        assert str(error) == "nope"

    def test_an_explicit_code_wins(self) -> None:
        error = make_error(ErrorKindEnum.NOT_FOUND, "gone", code="VOICE_NOT_FOUND")
        assert isinstance(error, NotFoundError)
        assert error.code == "VOICE_NOT_FOUND"

    def test_every_kind_has_a_default(self) -> None:
        assert set(DEFAULT_ERRORS) == set(ErrorKindEnum)
        assert all(cls.kind is kind for kind, cls in DEFAULT_ERRORS.items())

    def test_details_are_copied(self) -> None:
        details: dict[str, Any] = {"a": 1}
        error = make_error(ErrorKindEnum.INVALID_INPUT, "m", details=details)
        details["a"] = 2
        assert isinstance(error, InvalidInputError)
        assert error.details == {"a": 1}

    def test_a_specific_class_is_built_as_itself(self) -> None:
        error = make_error(PasswordTooLongError, details={"max_bytes": 72})
        assert type(error) is PasswordTooLongError
        assert (error.message, error.code, error.details) == (
            "Password is too long",
            "PASSWORD_TOO_LONG",
            {"max_bytes": 72},
        )


class TestWithAFactory:
    def test_the_factory_error_is_built_with_the_same_context(self) -> None:
        register_error_factory(ErrorKindEnum.INVALID_INPUT, WebError)
        error = make_error(
            ErrorKindEnum.INVALID_INPUT,
            "bad seed",
            code="SEED",
            details={"field": "seed"},
        )
        assert type(error) is WebError
        assert (error.message, error.code, error.details) == (
            "bad seed",
            "SEED",
            {"field": "seed"},
        )

    def test_a_missing_code_reaches_the_factory_as_none(self) -> None:
        register_error_factory(ErrorKindEnum.INVALID_INPUT, WebError)
        error = make_error(ErrorKindEnum.INVALID_INPUT, "m")
        assert isinstance(error, WebError)
        assert error.code == "WEB_DEFAULT"
        assert error.details == {}

    def test_a_missing_message_reaches_the_factory_as_the_default(self) -> None:
        register_error_factory(ErrorKindEnum.CONFLICT, WebError)
        error = make_error(ErrorKindEnum.CONFLICT)
        assert isinstance(error, WebError)
        assert error.message == "Resource conflict"

    def test_other_kinds_keep_the_category_error(self) -> None:
        register_error_factory(ErrorKindEnum.INVALID_INPUT, WebError)
        assert type(make_error(ErrorKindEnum.NOT_FOUND, "m")) is NotFoundError

    def test_registration_returns_the_previous_factory(self) -> None:
        assert register_error_factory(ErrorKindEnum.FORBIDDEN, WebError) is None
        assert register_error_factory(ErrorKindEnum.FORBIDDEN, None) is WebError
        assert type(make_error(ErrorKindEnum.FORBIDDEN, "m")) is ForbiddenError

    def test_a_kind_factory_does_not_reach_a_specific_class(self) -> None:
        """``WebError`` is no ``PasswordTooLongError``: it must not be built."""
        register_error_factory(ErrorKindEnum.INVALID_INPUT, WebError)
        assert type(make_error(PasswordTooLongError)) is PasswordTooLongError


class TestWithAClass:
    def test_the_replacement_is_built(self) -> None:
        register_error_class(PasswordTooLongError, WebPasswordTooLongError)
        error = make_error(PasswordTooLongError, "too long", details={"n": 1})
        assert type(error) is WebPasswordTooLongError
        assert (error.message, error.code, error.details) == (
            "too long",
            "PASSWORD_TOO_LONG",
            {"n": 1},
        )

    def test_a_category_class_registration_serves_its_kind(self) -> None:
        class WebNotFoundError(NotFoundError):
            """A web layer's ``NotFoundError``."""

        register_error_class(NotFoundError, WebNotFoundError)
        assert type(make_error(ErrorKindEnum.NOT_FOUND, "m")) is WebNotFoundError
        assert type(make_error(NotFoundError, "m")) is WebNotFoundError

    def test_the_kind_factory_wins_over_the_category_class(self) -> None:
        class WebNotFoundError(NotFoundError):
            """A web layer's ``NotFoundError``."""

        register_error_class(NotFoundError, WebNotFoundError)
        register_error_factory(ErrorKindEnum.NOT_FOUND, WebError)
        assert type(make_error(ErrorKindEnum.NOT_FOUND, "m")) is WebError

    def test_a_category_registration_does_not_reach_a_specific_class(self) -> None:
        class WebInvalidError(InvalidInputError):
            """A web layer's ``InvalidInputError``."""

        register_error_class(InvalidInputError, WebInvalidError)
        assert type(make_error(PasswordTooLongError)) is PasswordTooLongError

    def test_registration_returns_the_previous_class(self) -> None:
        previous = register_error_class(PasswordTooLongError, WebPasswordTooLongError)
        assert previous is None
        removed = register_error_class(PasswordTooLongError, None)
        assert removed is WebPasswordTooLongError
        assert type(make_error(PasswordTooLongError)) is PasswordTooLongError

    def test_a_replacement_outside_the_class_is_refused(self) -> None:
        with pytest.raises(TypeError, match="must subclass PasswordTooLongError"):
            register_error_class(PasswordTooLongError, InvalidInputError)  # type: ignore[arg-type]

    def test_a_key_outside_the_family_is_refused(self) -> None:
        with pytest.raises(TypeError, match="not a TempestError subclass"):
            register_error_class(ValueError, None)  # type: ignore[type-var]


class TestIsolation:
    """The autouse fixture restores both registries between tests."""

    def test_first_registers(self) -> None:
        register_error_factory(ErrorKindEnum.NOT_FOUND, WebError)
        register_error_class(PasswordTooLongError, WebPasswordTooLongError)
        assert isinstance(make_error(ErrorKindEnum.NOT_FOUND, "m"), WebError)

    def test_second_sees_nothing_registered(self) -> None:
        assert type(make_error(ErrorKindEnum.NOT_FOUND, "m")) is NotFoundError
        assert type(make_error(PasswordTooLongError)) is PasswordTooLongError
