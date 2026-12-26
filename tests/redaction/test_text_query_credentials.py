"""The default policy hides credentials of a URL quoted in a log line.

tempest-fastapi-sdk#1287: ``?ticket=`` opens somebody's SSE stream and
``?key=`` is an API key, and neither name matched the default fragments.
"""

from __future__ import annotations

import io
import logging
import re

import pytest

from tempest_common.redaction import (
    DEFAULT_REDACT_PATTERNS,
    RedactionFilter,
    RedactionPolicy,
    register_credential_query_keys,
)


@pytest.fixture(autouse=True)
def _own_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give each test an empty registry."""
    monkeypatch.setattr(
        "tempest_common.redaction.url_redaction._registered_keys", set()
    )


def _logged(message: str, *args: object, error: BaseException | None = None) -> str:
    """Return what a handler with the default filter writes."""
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.addFilter(RedactionFilter())
    logger = logging.Logger("query-credentials")
    logger.addHandler(handler)
    logger.info(message, *args, exc_info=error)
    return buffer.getvalue()


@pytest.mark.parametrize("name", ["ticket", "key", "KEY"])
@pytest.mark.parametrize("before", ["?", "?page=2&"])
def test_hidden_in_the_message_and_the_rest_stays(name: str, before: str) -> None:
    line = _logged(f"HTTP Request: GET https://api.dev/x{before}{name}=SEGREDO&a=1 ok")

    assert line == (
        f"HTTP Request: GET https://api.dev/x{before}{name}=[REDACTED]&a=1 ok\n"
    )


def test_hidden_in_an_argument_and_in_a_traceback() -> None:
    assert "SEGREDO" not in _logged("GET %s", "/sse/stream?ticket=SEGREDO")

    try:
        raise RuntimeError("GET /geocode?key=SEGREDO failed")
    except RuntimeError as error:
        line = _logged("failed", error=error)

    assert "SEGREDO" not in line
    assert "key=[REDACTED] failed" in line


@pytest.mark.parametrize(
    "text",
    [
        "/x?ticket_id=42",
        "/x?monkey=1&keyboard=abnt",
        "/x?code=ERRO_X&state=SP",
        "cache miss, key=user:42",
        "opened ticket=SUP-42",
    ],
)
def test_left_alone(text: str) -> None:
    assert RedactionPolicy().redact_text(text) == text


def test_a_registered_name_is_hidden_from_then_on() -> None:
    policy = RedactionPolicy()
    before = policy.redact_text("/ws?pass_code=SEGREDO")
    register_credential_query_keys("pass_code")

    assert before == "/ws?pass_code=SEGREDO"
    assert policy.redact_text("/ws?pass_code=SEGREDO") == "/ws?pass_code=[REDACTED]"


def test_a_policy_that_replaced_the_patterns_is_not_extended() -> None:
    register_credential_query_keys("pass_code")
    policy = RedactionPolicy(patterns=[re.compile(r"\d{11}")])

    assert policy.redact_text("/ws?pass_code=x&key=y") == "/ws?pass_code=x&key=y"


def test_redacting_twice_changes_nothing() -> None:
    policy = RedactionPolicy(patterns=DEFAULT_REDACT_PATTERNS)
    once = policy.redact_text("GET /x?key=SEGREDO&ticket=OUTRO")

    assert policy.redact_text(once) == once
