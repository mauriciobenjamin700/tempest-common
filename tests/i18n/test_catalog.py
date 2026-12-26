"""``tempest_common.i18n``: negotiation, resolution and the built-in catalog.

Ported from ``tempest-fastapi-sdk``'s ``tests/exceptions/test_i18n.py`` and
the catalog half of ``tests/exceptions/test_value_error_codes.py``. The
tests that go through the SDK's exception handler (``TestClient``) stay
there.
"""

from __future__ import annotations

import pytest

from tempest_common.i18n import (
    DEFAULT_LOCALE,
    VALIDATION_KEY_PREFIX,
    MessageCatalog,
    default_message_catalog,
    parse_accept_language,
)


class TestParseAcceptLanguage:
    def test_orders_by_quality(self) -> None:
        """Tags come back ordered by descending q, stable on ties."""
        assert parse_accept_language("fr;q=0.5,en;q=0.9,pt-BR") == [
            "pt-BR",
            "en",
            "fr",
        ]

    def test_empty(self) -> None:
        assert parse_accept_language(None) == []
        assert parse_accept_language("") == []

    def test_ignores_wildcard(self) -> None:
        assert parse_accept_language("*") == []

    def test_a_malformed_quality_counts_as_one(self) -> None:
        assert parse_accept_language("en;q=abc,pt;q=0.5") == ["en", "pt"]


class TestMessageCatalog:
    def test_resolve_exact_and_primary_subtag(self) -> None:
        catalog = MessageCatalog({"pt-BR": {"X": "olá"}, "en-US": {"X": "hi"}})
        assert catalog.resolve("X", "pt-BR") == "olá"
        assert catalog.resolve("X", "pt") == "olá"
        assert catalog.resolve("X", "en") == "hi"
        assert catalog.resolve("X", "en-GB") == "hi"
        assert catalog.resolve("X", "pt_br") == "olá"

    def test_resolve_unknown_key_returns_none(self) -> None:
        catalog = MessageCatalog({"pt-BR": {"X": "olá"}})
        assert catalog.resolve("MISSING", "pt-BR") is None

    def test_resolve_formats_params(self) -> None:
        catalog = MessageCatalog({"pt-BR": {"X": "id {id} não encontrado"}})
        assert catalog.resolve("X", "pt-BR", {"id": 7}) == "id 7 não encontrado"

    def test_resolve_missing_param_returns_none(self) -> None:
        """A template naming a missing param resolves to ``None``, never braces."""
        catalog = MessageCatalog({"pt-BR": {"X": "id {id}"}})

        assert catalog.resolve("X", "pt-BR", {"other": 1}) is None
        assert catalog.resolve("X", "pt-BR") is None
        assert catalog.template("X", "pt-BR") == "id {id}"

    def test_resolve_without_placeholders_needs_no_params(self) -> None:
        catalog = MessageCatalog({"pt-BR": {"X": "sem campos"}})

        assert catalog.resolve("X", "pt-BR") == "sem campos"
        assert catalog.resolve("X", "pt-BR", {"a": 1}) == "sem campos"

    def test_supports_and_locales(self) -> None:
        catalog = MessageCatalog({"pt-BR": {}, "en-US": {}})
        assert catalog.locales == ["pt-br", "en-us"]
        assert catalog.supports("pt")
        assert catalog.supports("EN_us")
        assert not catalog.supports("fr")
        assert not catalog.supports("  ")

    def test_negotiate_prefers_available_locale(self) -> None:
        catalog = default_message_catalog()
        assert catalog.negotiate("fr-FR,en;q=0.8", default_locale="pt-BR") == "en"
        assert catalog.negotiate("fr-FR", default_locale="pt-BR") == "pt-BR"
        assert catalog.negotiate(None) == DEFAULT_LOCALE == "pt-BR"

    def test_merge_overlays_and_adds_locales(self) -> None:
        """Merge overrides keys and introduces new locales without mutating."""
        base = default_message_catalog()
        merged = base.merge(
            {
                "es": {"NOT_FOUND": "Recurso no encontrado"},
                "en-US": {"USER_NOT_FOUND": "User not found"},
            }
        )
        assert merged.resolve("NOT_FOUND", "es") == "Recurso no encontrado"
        assert merged.resolve("USER_NOT_FOUND", "en") == "User not found"
        assert merged.resolve("NOT_FOUND", "en") == "Resource not found"
        assert base.resolve("USER_NOT_FOUND", "en") is None

    def test_default_catalog_is_a_fresh_instance(self) -> None:
        assert default_message_catalog() is not default_message_catalog()


class TestBuiltinCodes:
    @pytest.mark.parametrize(
        ("code", "pt", "en"),
        [
            ("NOT_FOUND", "Recurso não encontrado", "Resource not found"),
            ("VALIDATION_ERROR", "Erro de validação", "Validation error"),
            ("UNAUTHORIZED", "Não autorizado", "Unauthorized"),
        ],
    )
    def test_both_locales(self, code: str, pt: str, en: str) -> None:
        catalog = default_message_catalog()
        assert catalog.resolve(code, "pt-BR") == pt
        assert catalog.resolve(code, "en") == en


class TestValueErrorCodes:
    """The codes the BR validators of ``tempest_common.br`` carry."""

    @pytest.mark.parametrize("locale", ["pt-BR", "en-US"])
    def test_every_code_is_translated_in_both_locales(self, locale: str) -> None:
        catalog = default_message_catalog()
        codes = [
            "AMBIGUOUS_PIX_PHONE_KEY",
            "INVALID_CAR_PLATE",
            "INVALID_CEP",
            "INVALID_CNPJ",
            "INVALID_CPF",
            "INVALID_CPF_CNPJ",
            "INVALID_MOBILE_PHONE_BR",
            "INVALID_PHONE_BR",
            "INVALID_PIX_KEY",
            "INVALID_UF",
            "UNKNOWN_CITY",
        ]

        missing = [
            code
            for code in codes
            if catalog.template(f"{VALIDATION_KEY_PREFIX}{code}", locale) is None
        ]

        assert missing == []

    def test_params_are_interpolated(self) -> None:
        catalog = default_message_catalog()
        assert (
            catalog.resolve(f"{VALIDATION_KEY_PREFIX}INVALID_UF", "pt", {"value": "ZZ"})
            == "UF inválida: ZZ"
        )

    def test_upper_snake_codes_never_collide_with_pydantic_types(self) -> None:
        """The namespace is shared; the casing is what keeps it safe."""
        catalog = default_message_catalog()

        assert catalog.template(f"{VALIDATION_KEY_PREFIX}value_error", "pt-BR") == (
            "Valor inválido: {error}"
        )
