"""Tests for the exception describers of :mod:`tempest_common.redaction`."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated, Literal

import pytest
from pydantic import (
    BaseModel,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from tempest_common.logging import LogUtils
from tempest_common.redaction import (
    MAX_DESCRIBED_ERRORS,
    WITHHELD_VALIDATION_MESSAGE,
    RedactedError,
    describe_exception,
    describe_validation_errors,
    dotted_type_name,
    exceptions,
    register_exception_describer,
    safe_exc_info,
)

SECRET: str = "hunter2"
VALIDATION_TYPE: str = "pydantic_core._pydantic_core.ValidationError"


class SignupSchema(BaseModel):
    """A form whose password is refused for being short."""

    email: str
    password: str = Field(min_length=8)


class GatewayError(Exception):
    """An application error raised from a validation one."""


class DriverError(Exception):
    """Stands in for an exception whose text quotes the row."""


@pytest.fixture(autouse=True)
def isolated_registry() -> Iterator[None]:
    """Leave the process-wide registry as each test found it."""
    before = dict(exceptions._DESCRIBERS)
    yield
    exceptions._DESCRIBERS.clear()
    exceptions._DESCRIBERS.update(before)


def refuse(model: type[BaseModel], **payload: object) -> ValidationError:
    """Validate a payload that must fail and return the error, raised.

    Args:
        model (type[BaseModel]): The model.
        **payload (object): The input.

    Returns:
        ValidationError: The error, with a real traceback.
    """
    try:
        model.model_validate(payload)
    except ValidationError as error:
        return error
    raise AssertionError("the payload was accepted")


def refused_password() -> ValidationError:
    """Return the error of a refused password.

    Returns:
        ValidationError: The error, with a real traceback.
    """
    return refuse(SignupSchema, email="a@b.c", password=SECRET)


def formatted(error: BaseException) -> str:
    """Format a traceback the way ``logging`` does.

    Args:
        error (BaseException): The exception.

    Returns:
        str: The whole traceback, chain included.
    """
    return "".join(traceback.format_exception(error))


def caught(raiser: Callable[[], None]) -> BaseException:
    """Run a function and return what it raises.

    Args:
        raiser (Callable[[], None]): The function.

    Returns:
        BaseException: The exception, with a real traceback.
    """
    try:
        raiser()
    except BaseException as error:
        return error
    raise AssertionError("nothing was raised")


def raise_from_cause() -> None:
    """Raise with the validation error as ``__cause__``."""
    try:
        raise refused_password()
    except ValidationError as error:
        raise GatewayError("could not sign up") from error


def raise_in_context() -> None:
    """Raise with the validation error as ``__context__``."""
    try:
        raise refused_password()
    except ValidationError:
        raise GatewayError("could not sign up")  # noqa: B904


def raise_group() -> None:
    """Raise an exception group holding the validation error."""
    raise ExceptionGroup("batch", [RuntimeError("other"), refused_password()])


def raise_quoting() -> None:
    """Raise with the validation text copied into the message."""
    try:
        raise refused_password()
    except ValidationError as error:
        raise GatewayError(f"could not sign up: {error}") from error


class TestThePremise:
    """The raw text leaks, so the tests below are not vacuous."""

    def test_the_raw_error_prints_the_value(self) -> None:
        assert SECRET in str(refused_password())
        for raiser in (raise_from_cause, raise_in_context, raise_group):
            assert SECRET in formatted(caught(raiser))


class TestDescribeException:
    """The text for the message."""

    def test_a_validation_error_keeps_model_loc_message_and_type(self) -> None:
        assert describe_exception(refused_password()) == (
            f"{VALIDATION_TYPE}: SignupSchema: 1 validation error; password: "
            "String should have at least 8 characters [string_too_short]"
        )

    def test_several_errors_and_a_nested_location(self) -> None:
        class Order(BaseModel):
            items: list[SignupSchema]

        text = describe_exception(refuse(Order, items=[{"password": SECRET}]))
        assert "Order: 2 validation errors; items.0.email: Field required" in text
        assert SECRET not in text

    @pytest.mark.parametrize(
        ("error", "expected"),
        [
            (RuntimeError("gateway timeout"), "RuntimeError: gateway timeout"),
            (RuntimeError(), "RuntimeError"),
            (KeyError("id"), "KeyError: 'id'"),
            (GatewayError("x"), f"{__name__}.GatewayError: x"),
            (
                ExceptionGroup("batch", [ValueError("a"), ValueError("b")]),
                "ExceptionGroup: batch (2 sub-exceptions)",
            ),
        ],
    )
    def test_any_other_exception_keeps_its_text(
        self, error: BaseException, expected: str
    ) -> None:
        assert describe_exception(error) == expected
        assert traceback.format_exception_only(error)[0].strip() == expected

    def test_a_wrapper_that_quotes_the_error_is_cleaned(self) -> None:
        text = describe_exception(caught(raise_quoting))
        assert SECRET not in text
        assert text.startswith(f"{__name__}.GatewayError: could not sign up: ")
        assert "password: String should have at least 8 characters" in text

    @pytest.mark.parametrize(
        "render",
        [
            lambda error: f"job: {error!r}",
            lambda error: f"job: {[str(error)]}",
            lambda error: f"job: {[str(error) + chr(34) + chr(39)]}",
        ],
        ids=["repr", "in a list", "with both quotes"],
    )
    @pytest.mark.parametrize("value", ["Xanadu", "Xana'du", 'Xana"du'])
    def test_an_error_quoted_through_repr_is_cleaned(
        self, render: Callable[[BaseException], str], value: str
    ) -> None:
        """``repr`` escapes the line breaks, and the text is another one."""

        class CitySchema(BaseModel):
            city: str

            @field_validator("city")
            @classmethod
            def _refuse(cls, city: str) -> str:
                raise ValueError(f"{city} is unknown")

        cause = refuse(CitySchema, city=value)
        wrapper = GatewayError(f"refused: {cause}")
        wrapper.__cause__ = cause
        outer = GatewayError(render(wrapper))
        outer.__cause__ = wrapper

        text = formatted(safe_exc_info(outer))
        assert "Xana" not in text
        assert "CitySchema: 1 validation error; city:" in text

    def test_a_failing_str_does_not_raise(self) -> None:
        class BrokenError(Exception):
            def __str__(self) -> str:
                raise RuntimeError("no text")

        assert "str() failed" in describe_exception(BrokenError())


def _entry_text(message: str, value: object) -> str:
    """Summarize one entry of ``errors()``.

    Args:
        message (str): The entry's ``msg``.
        value (object): The entry's ``input``.

    Returns:
        str: The summary.
    """
    return describe_validation_errors(
        [{"type": "value_error", "loc": ("cpf",), "msg": message, "input": value}]
    )


class TestMessagesThatQuoteTheInput:
    """A validator's own message may carry the value back."""

    def test_a_field_validator_that_echoes_is_withheld(self) -> None:
        class Weak(BaseModel):
            password: str

            @field_validator("password")
            @classmethod
            def check(cls, value: str) -> str:
                raise ValueError(f"{value} is too common")

        text = describe_exception(refuse(Weak, password=SECRET))
        assert SECRET not in text
        assert f"password: {WITHHELD_VALIDATION_MESSAGE} [value_error]" in text

    def test_a_field_validator_that_does_not_echo_is_kept(self) -> None:
        class Weak(BaseModel):
            password: str

            @field_validator("password")
            @classmethod
            def check(cls, value: str) -> str:
                raise ValueError("pick a stronger one")

        text = describe_exception(refuse(Weak, password=SECRET))
        assert "password: Value error, pick a stronger one [value_error]" in text

    def test_the_normalized_value_counts_as_an_echo(self) -> None:
        class Person(BaseModel):
            cpf: str

            @field_validator("cpf")
            @classmethod
            def check(cls, value: str) -> str:
                digits = value.replace(".", "").replace("-", "")
                raise ValueError(f"invalid CPF {digits}")

        text = describe_exception(refuse(Person, cpf="123.456.789-00"))
        assert "12345678900" not in text

    def test_a_model_validator_quoting_one_field_is_withheld(self) -> None:
        class Login(BaseModel):
            email: str
            password: str

            @model_validator(mode="after")
            def check(self) -> Login:
                raise ValueError(f"wrong pair {self.email}/{self.password}")

        text = describe_exception(refuse(Login, email="a@b.c", password=SECRET))
        assert SECRET not in text
        assert WITHHELD_VALIDATION_MESSAGE in text

    def test_a_custom_error_type_is_checked(self) -> None:
        class Weak(BaseModel):
            password: str

            @field_validator("password")
            @classmethod
            def check(cls, value: str) -> str:
                raise PydanticCustomError("weak", "{word} is weak", {"word": value})

        text = describe_exception(refuse(Weak, password=SECRET))
        assert SECRET not in text
        assert "[weak]" in text

    def test_a_refused_union_tag_is_withheld(self) -> None:
        class Cat(BaseModel):
            kind: Literal["cat"]

        class Dog(BaseModel):
            kind: Literal["dog"]

        class Home(BaseModel):
            pet: Annotated[Cat | Dog, Field(discriminator="kind")]

        text = describe_exception(refuse(Home, pet={"kind": SECRET}))
        assert SECRET not in text
        assert "[union_tag_invalid]" in text

    def test_a_template_message_is_kept_whatever_the_input(self) -> None:
        text = describe_exception(refuse(SignupSchema, email="x", password="8"))
        assert "String should have at least 8 characters" in text

    @pytest.mark.parametrize(
        ("message", "value"),
        [
            ("wrong cvv123", {"cvv": "123"}),
            ("CVV 1-2-3 refused", {"cvv": "123"}),
            ("bad token xZuleide9y", {"token": "Zuleide9"}),
            ("unknown contact ana@example.com", {"by": {"ana@example.com": 1}}),
            ("unknown document 12345678900", {"by": {"12345678900": None}}),
        ],
    )
    def test_a_quoted_value_is_withheld(self, message: str, value: object) -> None:
        assert _entry_text(message, value) == (
            f"1 validation error; cpf: {WITHHELD_VALIDATION_MESSAGE} [value_error]"
        )

    @pytest.mark.parametrize(
        ("message", "value"),
        [
            ("invalid period", {"id": 77, "name": "Zuleide"}),
            ("start must come before end", {"start": "2026-02", "end": "2026-01"}),
            ("quantity must be at most 10", {"quantity": 1}),
            ("resposta fora do prazo", {"uf": "SP"}),
        ],
    )
    def test_a_field_name_or_a_short_value_inside_a_word_is_not_a_quote(
        self, message: str, value: object
    ) -> None:
        assert _entry_text(message, value) == (
            f"1 validation error; cpf: {message} [value_error]"
        )


class TestDescribeValidationErrors:
    """The ``errors()`` shape a web framework shares with pydantic."""

    def test_input_and_ctx_are_left_out(self) -> None:
        entry: dict[str, object] = {
            "type": "string_too_short",
            "loc": ("body", "password"),
            "msg": "String should have at least 8 characters",
            "input": SECRET,
            "ctx": {"min_length": 8, "seen": SECRET},
        }
        assert describe_validation_errors([entry]) == (
            "1 validation error; body.password: "
            "String should have at least 8 characters [string_too_short]"
        )

    def test_the_list_is_capped(self) -> None:
        total = MAX_DESCRIBED_ERRORS + 5
        entries: list[dict[str, object]] = [
            {"type": "missing", "loc": (n,), "msg": "Field required"}
            for n in range(total)
        ]
        text = describe_validation_errors(entries)
        assert text.startswith(f"{total} validation errors; 0: Field required")
        assert text.endswith("; and 5 more")

    def test_it_stays_on_one_line(self) -> None:
        entry: dict[str, object] = {
            "type": "extra_forbidden",
            "loc": ("name\nERROR forged line",),
            "msg": "Extra inputs are not permitted",
        }
        assert "\n" not in describe_validation_errors([entry])


class TestSafeExcInfo:
    """The exception for ``exc_info=``."""

    def test_any_other_exception_comes_back_itself(self) -> None:
        error = RuntimeError("kaboom")
        assert safe_exc_info(error) is error

    @pytest.mark.parametrize(
        "raiser", [raise_from_cause, raise_in_context, raise_group, raise_quoting]
    )
    def test_the_value_is_gone_from_every_place(
        self, raiser: Callable[[], None]
    ) -> None:
        text = formatted(safe_exc_info(caught(raiser)))
        assert SECRET not in text
        assert "password: String should have at least 8 characters" in text

    def test_the_links_around_it_keep_their_text(self) -> None:
        assert f"{__name__}.GatewayError: could not sign up" in formatted(
            safe_exc_info(caught(raise_from_cause))
        )
        group = formatted(safe_exc_info(caught(raise_group)))
        assert "RuntimeError: other" in group
        assert "ExceptionGroup: batch (2 sub-exceptions)" in group

    def test_the_frames_are_kept(self) -> None:
        original = refused_password()
        safe = safe_exc_info(original)
        assert isinstance(safe, RedactedError)
        assert safe.original_type == VALIDATION_TYPE
        assert traceback.extract_tb(safe.__traceback__) == traceback.extract_tb(
            original.__traceback__
        )

    def test_the_original_is_not_changed(self) -> None:
        original = caught(raise_from_cause)
        cause = original.__cause__
        safe_exc_info(original)
        assert original.__cause__ is cause
        assert SECRET in formatted(original)

    def test_the_last_line_is_what_describe_says(self) -> None:
        error = refused_password()
        last = formatted(safe_exc_info(error)).strip().splitlines()[-1]
        assert last.endswith(describe_exception(error))

    def test_notes_are_kept_without_the_value(self) -> None:
        def raiser() -> None:
            try:
                raise refused_password()
            except ValidationError as error:
                outer = GatewayError("could not sign up")
                outer.add_note("tenant 7")
                outer.add_note(f"detail: {error}")
                raise outer from error

        text = formatted(safe_exc_info(caught(raiser)))
        assert "tenant 7" in text
        assert "detail: SignupSchema: 1 validation error" in text
        assert SECRET not in text

    def test_a_cycle_in_the_chain_ends(self) -> None:
        first = GatewayError("first")
        first.__context__ = refused_password()
        first.__context__.__context__ = first
        assert SECRET not in formatted(safe_exc_info(first))

    def test_a_group_with_a_base_exception_is_rebuilt(self) -> None:
        group = BaseExceptionGroup("stop", [KeyboardInterrupt(), refused_password()])
        text = formatted(safe_exc_info(group))
        assert "KeyboardInterrupt" in text
        assert SECRET not in text


class TestRegistry:
    """A package declares the types it knows."""

    @staticmethod
    def refused_row() -> BaseException:
        """Return an error raised from one that quotes the row.

        Returns:
            BaseException: The outer error, with a real traceback.
        """

        def raiser() -> None:
            try:
                raise DriverError(f"Key (cpf)=({SECRET}) already exists")
            except DriverError as error:
                raise GatewayError(f"insert refused: {error}") from error

        return caught(raiser)

    def test_a_registered_type_is_summarized(self) -> None:
        assert SECRET in formatted(safe_exc_info(self.refused_row()))

        register_exception_describer(DriverError, lambda error: "unique violation")
        text = formatted(safe_exc_info(self.refused_row()))
        assert SECRET not in text
        assert f"{__name__}.DriverError: unique violation" in text
        assert "GatewayError: insert refused: unique violation" in text

    def test_a_subclass_uses_the_most_specific_describer(self) -> None:
        class TimeoutDriverError(DriverError):
            """A more specific driver error."""

        register_exception_describer(DriverError, lambda error: "driver")
        name = dotted_type_name(TimeoutDriverError())
        assert describe_exception(TimeoutDriverError("x")) == f"{name}: driver"
        register_exception_describer(TimeoutDriverError, lambda error: "timeout")
        assert describe_exception(TimeoutDriverError("x")) == f"{name}: timeout"

    def test_what_caused_a_registered_error_is_hidden_too(self) -> None:
        def raiser() -> None:
            try:
                raise DriverError(f"Key (cpf)=({SECRET}) already exists")
            except DriverError as driver:
                raise GatewayError("integrity") from driver

        register_exception_describer(GatewayError, lambda error: "unique violation")
        safe = safe_exc_info(caught(raiser))
        assert SECRET not in formatted(safe)
        assert safe.__cause__ is None

    def test_a_summary_is_not_searched_for_other_texts(self) -> None:
        """The driver's text is one letter that the summary also has."""

        def raiser() -> None:
            try:
                raise DriverError("u")
            except DriverError as driver:
                error = LookupError("refused row")
                error.__cause__ = driver
                raise GatewayError(f"insert: {error}") from error

        register_exception_describer(LookupError, lambda error: "unique")
        text = describe_exception(caught(raiser))
        assert text == f"{__name__}.GatewayError: insert: unique"

    def test_a_describer_that_fails_hides_the_text(self) -> None:
        def broken(error: DriverError) -> str:
            raise LookupError(str(error))

        register_exception_describer(DriverError, broken)
        text = describe_exception(DriverError(SECRET))
        assert SECRET not in text
        assert "LookupError" in text

    def test_removing_returns_what_was_there(self) -> None:
        def describe(error: DriverError) -> str:
            return "driver"

        assert register_exception_describer(DriverError, describe) is None
        assert register_exception_describer(DriverError, None) is describe
        assert safe_exc_info(DriverError("x")).args == ("x",)


class TestLogUtils:
    """The two together, down to the file."""

    @pytest.mark.parametrize("method", ["error", "error_500", "exception", "warning"])
    def test_the_file_never_has_the_value(self, tmp_path: Path, method: str) -> None:
        log = LogUtils(f"safe.{method}", log_dir=tmp_path, stdout=False, scope="logger")
        try:
            raise_from_cause()
        except GatewayError as error:
            getattr(log, method)(
                "signup failed: %s",
                describe_exception(error.__cause__ or error),
                exc_info=safe_exc_info(error),
            )
        for handler in list(log.logger.handlers):
            log.logger.removeHandler(handler)
            handler.close()
        written = "".join(path.read_text("utf-8") for path in tmp_path.iterdir())
        assert "raise_from_cause" in written
        assert "String should have at least 8 characters" in written
        assert SECRET not in written

    def test_an_exception_can_be_logged_outside_an_except(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        error = caught(raise_from_cause)
        log = LogUtils("safe.outside", log_dir=None, stdout=False, scope="logger")
        log.logger.propagate = True
        with caplog.at_level(logging.INFO, logger="safe.outside"):
            log.info("late", exc_info=error)
        attached = caplog.records[-1].exc_info
        assert attached
        assert attached[1] is error
