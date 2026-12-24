"""Tests for :mod:`tempest_common.redaction.url_redaction`."""

from __future__ import annotations

import pytest

from tempest_common.redaction import (
    CREDENTIAL_QUERY_KEYS,
    CREDENTIAL_QUERY_PATTERN,
    REDACTED,
    RedactionPolicy,
    credential_query_keys,
    credential_query_pattern,
    redact_request_url,
    register_credential_query_keys,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("/auth/password-reset/abc123", f"/auth/password-reset/{REDACTED}"),
        ("/auth/password-reset/request", "/auth/password-reset/request"),
        ("expires=60&signature=dead", f"expires=60&signature={REDACTED}"),
        ("code=4/0Ab&state=xyz", f"code={REDACTED}&state={REDACTED}"),
        (
            "/auth/oauth/google/callback?state=s1&code=c2",
            f"/auth/oauth/google/callback?state={REDACTED}&code={REDACTED}",
        ),
        ("STATE=s1&Code=c2#frag", f"STATE={REDACTED}&Code={REDACTED}#frag"),
        ("country_code=BR&zipcode=1&page=2", "country_code=BR&zipcode=1&page=2"),
        ("code=&state=", "code=&state="),
        ("ticket=SEGREDO&code=c", f"ticket={REDACTED}&code={REDACTED}"),
        ("/sse/stream?ticket=eyJ.a.b", f"/sse/stream?ticket={REDACTED}"),
        ("ws://h/ws?token=eyJ.a.b&v=1", f"ws://h/ws?token={REDACTED}&v=1"),
        ("ticket_id=7&eticket=9", "ticket_id=7&eticket=9"),
        ("/auth/oauth/google/callback", "/auth/oauth/google/callback"),
    ],
)
def test_redact_request_url(value: str, expected: str) -> None:
    assert redact_request_url(value) == expected


def test_replacement_is_used_verbatim() -> None:
    assert redact_request_url("code=abc", replacement="***") == "code=***"


def test_replacement_with_a_space_is_not_redacted_twice() -> None:
    redacted = redact_request_url("token=abc&ticket=def", replacement="<not shown>")
    assert redacted == "token=<not shown>&ticket=<not shown>"


def test_pattern_works_as_a_policy_extra_pattern() -> None:
    policy = RedactionPolicy(extra_patterns=(CREDENTIAL_QUERY_PATTERN,))
    text = "GET /auth/oauth/github/callback?code=LIVECODE&state=LIVESTATE"
    redacted = policy.redact_text(text)
    assert "LIVECODE" not in redacted
    assert "LIVESTATE" not in redacted
    assert "code=" in redacted


class TestRegistry:
    @pytest.fixture(autouse=True)
    def _isolated_registry(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Start each test with no registered name, and restore after it.

        Args:
            monkeypatch (pytest.MonkeyPatch): Undoes the replacement.
        """
        monkeypatch.setattr(
            "tempest_common.redaction.url_redaction._registered_keys", set()
        )

    def test_registered_name_is_hidden_from_then_on(self) -> None:
        assert redact_request_url("invite=abc") == "invite=abc"
        register_credential_query_keys("invite")
        assert redact_request_url("invite=abc&page=2") == f"invite={REDACTED}&page=2"
        assert redact_request_url("/join?Invite=abc") == f"/join?Invite={REDACTED}"

    def test_registered_name_is_matched_literally(self) -> None:
        register_credential_query_keys("a.b")
        assert redact_request_url("a.b=1&axb=2") == f"a.b={REDACTED}&axb=2"

    def test_repeated_default_and_empty_names_change_nothing(self) -> None:
        register_credential_query_keys("ticket", "Token", "")
        assert credential_query_keys() == CREDENTIAL_QUERY_KEYS
        assert credential_query_pattern() is CREDENTIAL_QUERY_PATTERN
        assert redact_request_url("page=2&=x") == "page=2&=x"

    def test_registered_names_follow_the_defaults(self) -> None:
        register_credential_query_keys("zeta", "alpha")
        assert credential_query_keys() == (*CREDENTIAL_QUERY_KEYS, "alpha", "zeta")
