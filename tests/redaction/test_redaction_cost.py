"""Redaction reads every logged line, so a hostile one must stay cheap."""

import time

import pytest

from tempest_common.redaction import REDACTED, RedactionPolicy, make_sentry_before_send
from tempest_common.redaction.policy import EMAIL_PATTERN

LENGTH: int = 100_000
"""Characters of the hostile text: a body or a path logged whole."""

BUDGET_SECONDS: float = 1.0
"""Far above what a linear pass takes (milliseconds) and well below what the
quadratic e-mail pattern took on this length (4.6 s)."""


@pytest.mark.parametrize("unit", ["z", "a.", "a@", "a@b.", "a@b.co", "a@b.co1", "eyJ"])
@pytest.mark.parametrize("prefix", ["", "a@"])
def test_a_long_run_is_read_in_linear_time(unit: str, prefix: str) -> None:
    text = prefix + unit * (LENGTH // len(unit))
    before = time.perf_counter()
    RedactionPolicy().redact_text(text)
    assert time.perf_counter() - before < BUDGET_SECONDS


@pytest.mark.parametrize("unit", ["a", "a@", "a@b.", "a@b.co", "a@b.co1"])
def test_a_match_that_fails_does_not_retry(unit: str) -> None:
    text = unit * (LENGTH // len(unit)) + "!"
    before = time.perf_counter()
    assert EMAIL_PATTERN.fullmatch(text) is None
    assert time.perf_counter() - before < BUDGET_SECONDS


def test_a_long_text_cut_by_sentry_is_read_in_linear_time() -> None:
    error = ValueError("unrelated")
    event = {"message": "z" * LENGTH + "..."}
    before = time.perf_counter()
    make_sentry_before_send()(event, {"exc_info": (ValueError, error, None)})
    assert time.perf_counter() - before < BUDGET_SECONDS


@pytest.mark.parametrize(
    "text",
    [
        "a@b.co1@c.com",
        "a@b.co_x@c.com",
        "a@b.coa@b.co",
        "a@b.co-@c.com",
    ],
)
def test_glued_addresses_are_all_hidden(text: str) -> None:
    assert EMAIL_PATTERN.sub(REDACTED, text) == REDACTED


@pytest.mark.parametrize("text", ["@c.com", "a@b", "a@b.c", "user at b.com", "%@"])
def test_what_is_no_address_stays(text: str) -> None:
    assert EMAIL_PATTERN.sub(REDACTED, text) == text
