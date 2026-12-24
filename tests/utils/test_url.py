"""Tests for :func:`tempest_common.utils.mask_url_password`."""

from __future__ import annotations

import time

import pytest

from tempest_common.utils import mask_url_password

_SECRETS = (
    "db-secret",
    "redis-secret",
    "rabbit-secret",
    "pw2",
    "p@ss",
    "zzz",
)


class TestMaskUrlPassword:
    """Every credential shape comes back masked, and nothing else changes."""

    def test_ordinary_url(self) -> None:
        assert (
            mask_url_password("postgresql+asyncpg://u:db-secret@h:5432/app")
            == "postgresql+asyncpg://u:***@h:5432/app"
        )

    def test_password_containing_an_at_sign(self) -> None:
        masked = mask_url_password("amqp://u:p@ss@h/")
        assert "p@ss" not in masked
        assert masked == "amqp://u:***@h/"

    def test_password_only_userinfo(self) -> None:
        assert mask_url_password("redis://:redis-secret@h:6379/0") == (
            "redis://:***@h:6379/0"
        )

    def test_host_list_masks_every_segment(self) -> None:
        masked = mask_url_password("amqp://u:pw@h1,u:pw2@h2/")
        assert masked == "amqp://u:***@h1,u:***@h2/"

    def test_query_string_password_is_masked(self) -> None:
        masked = mask_url_password("postgresql://u:pw@h/db?password=zzz")
        assert masked == "postgresql://u:***@h/db?password=***"

    def test_query_secret_names_after_ampersand(self) -> None:
        masked = mask_url_password("postgresql://u:pw@h/db?x=1&pwd=zzz&secret=yyy")
        assert "zzz" not in masked
        assert "yyy" not in masked
        assert "pwd=***" in masked
        assert "secret=***" in masked

    def test_url_inside_a_sentence_is_masked(self) -> None:
        masked = mask_url_password("cannot reach redis://:redis-secret@h:6379/0")
        assert "redis-secret" not in masked
        assert masked == "cannot reach redis://:***@h:6379/0"

    def test_two_urls_in_one_message_are_both_masked(self) -> None:
        masked = mask_url_password(
            "cannot reach postgresql://u:db-secret@h/db nor amqp://g:rabbit-secret@h2/"
        )
        for secret in ("db-secret", "rabbit-secret"):
            assert secret not in masked

    def test_url_glued_to_another_is_masked(self) -> None:
        masked = mask_url_password("://a,http://user:s3cr3t@host")
        assert masked == "://a,http://user:***@host"

    def test_long_text_without_a_url_is_read_once(self) -> None:
        before = time.perf_counter()
        for unit in ("a", "a:", "http://", "u:p@", "http://u:p@,"):
            mask_url_password(unit * (100_000 // len(unit)))
        assert time.perf_counter() - before < 1.0

    def test_url_without_credentials_is_unchanged(self) -> None:
        for url in (
            "sqlite+aiosqlite:///:memory:",
            "postgresql://host/db",
            "sqlite+aiosqlite:///./file.db",
        ):
            assert mask_url_password(url) == url

    @pytest.mark.parametrize("secret", _SECRETS)
    def test_no_secret_leaks_from_the_shapes(self, secret: str) -> None:
        for url in (
            "amqp://u:p@ss@h/",
            "amqp://u:pw@h1,u:pw2@h2/",
            "amqp://u:pw@h1,u:pw2@h2/?password=zzz",
            "postgresql+asyncpg://u:db-secret@h/db",
            "redis://:redis-secret@h:6379/0",
            "amqp://g:rabbit-secret@h:5672/",
        ):
            assert secret not in mask_url_password(url)
