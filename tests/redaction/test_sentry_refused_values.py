"""``make_sentry_before_send`` hides the value a validation refused.

Runs the real ``sentry-sdk`` and reads the event off a transport: what is
asserted is what would have left the process.
"""

import logging
from collections.abc import Callable, Iterator
from typing import Any, ClassVar, NoReturn

import pytest
import sentry_sdk
from pydantic import BaseModel, Field, field_validator
from sentry_sdk.envelope import Envelope
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.transport import Transport

from tempest_common.redaction import (
    SENTRY_FILTERED,
    RedactionPolicy,
    make_sentry_before_send,
    register_exception_describer,
)

SECRET: str = "Zuleide99X"
ECHOED: str = "Xanadu"


class _Signup(BaseModel):
    """Refuses both fields: one by template, one by a message that echoes.

    Attributes:
        nickname (str): Too short to hold :data:`SECRET`.
        city (str): Always refused, with the value in the message.
    """

    nickname: str = Field(max_length=5)
    city: str

    @field_validator("city")
    @classmethod
    def _refuse(cls, value: str) -> str:
        """Refuse any city, quoting it.

        Args:
            value (str): The city.

        Raises:
            ValueError: Always.
        """
        raise ValueError(f"{value} is unknown")


class _GatewayError(Exception):
    """A library's exception that quotes the caller's data."""


class _Capture(Transport):
    """A transport that keeps the event payloads instead of sending them."""

    events: ClassVar[list[dict[str, Any]]] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        """Keep every event item of ``envelope``.

        Args:
            envelope (Envelope): What the client would have sent.
        """
        for item in envelope.items:
            if item.type == "event" and item.payload.json is not None:
                _Capture.events.append(item.payload.json)


SentEvent = Callable[..., dict[str, Any]]


@pytest.fixture
def sent() -> Iterator[SentEvent]:
    """Run a failure through a real Sentry client.

    Yields:
        SentEvent: Takes what to run, the policy and extra ``init``
        arguments, and returns the event the transport received.
    """

    def run(
        fail: Callable[[], None],
        policy: RedactionPolicy | None = None,
        **options: Any,
    ) -> dict[str, Any]:
        _Capture.events.clear()
        sentry_sdk.init(
            dsn="http://key@localhost/1",
            transport=_Capture,
            auto_enabling_integrations=False,
            integrations=[LoggingIntegration(event_level=logging.ERROR)],
            before_send=make_sentry_before_send(policy),
            **options,
        )
        fail()
        sentry_sdk.flush()
        assert len(_Capture.events) == 1
        return _Capture.events[0]

    yield run
    sentry_sdk.get_client().close()
    sentry_sdk.init(auto_enabling_integrations=False)


def _wrap() -> NoReturn:
    """Raise a wrapper that carries the whole text of a validation error.

    Raises:
        RuntimeError: Always.
    """
    try:
        _Signup(nickname=SECRET, city=ECHOED)
    except ValueError as error:
        raise RuntimeError(f"signup failed: {error}") from error
    raise AssertionError


def _captured() -> None:
    """Send the wrapper as an exception event."""
    try:
        _wrap()
    except RuntimeError:
        sentry_sdk.capture_exception()


def _values(event: dict[str, Any]) -> list[str]:
    """Return the text of each exception of the event.

    Args:
        event (dict[str, Any]): The event as sent.

    Returns:
        list[str]: The texts, the cause first.
    """
    return [value["value"] for value in event["exception"]["values"]]


class TestCapturedException:
    """The exception, its wrapper and the frames that hold it."""

    @pytest.mark.parametrize("policy", [None, RedactionPolicy()])
    def test_the_value_is_nowhere_in_the_event(
        self, sent: SentEvent, policy: RedactionPolicy | None
    ) -> None:
        event = sent(_captured, policy)

        cause, wrapper = _values(event)
        assert cause.startswith("_Signup: 2 validation errors; nickname: String should")
        assert "[string_too_long]" in cause
        assert wrapper == f"signup failed: {cause}"
        assert SECRET not in str(event)
        assert ECHOED not in str(event)

    @pytest.mark.parametrize("limit", [140, 160, 400])
    def test_a_text_sentry_cut_is_recognised(self, sent: SentEvent, limit: int) -> None:
        event = sent(_captured, max_value_length=limit)

        assert _values(event)[1].startswith("signup failed: _Signup: 2 validation")
        assert SECRET not in str(event)
        assert ECHOED not in str(event)

    def test_a_registered_exception_is_summarized(self, sent: SentEvent) -> None:
        def fail() -> None:
            try:
                raise _GatewayError(f"{SECRET} was refused")
            except _GatewayError:
                sentry_sdk.capture_exception()

        previous = register_exception_describer(
            _GatewayError, lambda _error: "the gateway refused"
        )
        try:
            event = sent(fail)
        finally:
            register_exception_describer(_GatewayError, previous)

        assert _values(event) == ["the gateway refused"]
        assert SECRET not in str(event)

    def test_any_other_exception_is_untouched(self, sent: SentEvent) -> None:
        def fail() -> None:
            try:
                raise RuntimeError("the disk is full...")
            except RuntimeError:
                sentry_sdk.capture_exception()

        assert _values(sent(fail)) == ["the disk is full..."]


class TestLoggedText:
    """The error reaches Sentry as text, with no exception beside it."""

    def test_input_value_is_hidden(self, sent: SentEvent) -> None:
        def fail() -> None:
            try:
                _Signup(nickname=SECRET, city="")
            except ValueError as error:
                logging.getLogger("tests.sentry").error(f"refused: {error}")

        event = sent(fail)

        text = str(event["logentry"])
        assert f"[type=string_too_long, input_value={SENTRY_FILTERED}" in text
        assert SECRET not in str(event)


def test_a_hint_of_another_shape_is_ignored() -> None:
    before_send = make_sentry_before_send()
    for hint in (None, {}, {"exc_info": None}, {"exc_info": (None, None, None)}):
        assert before_send({"message": "ok"}, hint) == {"message": "ok"}
