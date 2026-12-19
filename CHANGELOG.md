# Changelog

Todas as mudanças relevantes deste pacote. O formato segue o
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o versionamento,
o [SemVer](https://semver.org/lang/pt-BR/).

## [Unreleased]

### Added

- Grupo D da onda 0.2.0 (issue #1104 do SDK), copiado do
  `tempest-fastapi-sdk` 1.3.1 com os mesmos nomes públicos:
  `tempest_common.security` com `constant_time_equal` (de
  `utils/_constant_time.py`, agora público), `generate_opaque_token`,
  `hash_opaque_token`, `verify_opaque_token` (de `utils/opaque_token.py`),
  `TOTPHelper`, `provisioning_qr_terminal`, `provisioning_qr_data_uri` e as
  constantes `PROVISIONING_QR_*` (de `utils/totp.py`, com `pyotp` e `segno`
  no extra novo `[totp]`); `tempest_common.money` com `parse_currency_br`,
  `format_currency_br`, `format_percent_br`, `format_quantity_br`,
  `quantize_money`, `CENT`, `HUNDRED` (de `utils/currency.py`) e
  `openpix_fee_cents`, `split_net`, `NetSplit`, `OpenPixFeeTiers`,
  `OPENPIX_FEE_TIERS`, `BASIS_POINTS_PER_UNIT` (de `wallet/money.py`);
  `tempest_common.introspection` com `accepts_keyword` (de
  `utils/_signature.py`, agora público). Páginas bilíngues Segurança,
  Dinheiro e Introspecção.

## [0.1.0] — 2026-12-19

Primeira versão. Os módulos foram copiados do `tempest-fastapi-sdk` 1.3.0
(issue #1099 de lá), com os mesmos nomes públicos, para o SDK e o
`tempest-agents` reexportarem os mesmos objetos.

### Adicionado

- `tempest_common.schemas`: `BaseSchema` (de `schemas/base.py` do SDK).
- `tempest_common.enums`: `BaseStrEnum`, `BaseIntEnum`, `LocaleEnum`,
  `normalize_locale_tag` (de `core/enums.py`).
- `tempest_common.context`: `request_id_ctx`, `get_request_id`,
  `set_request_id`, `clear_request_id` (de `core/context.py`).
- `tempest_common.http`: `HTTPClient` e companhia (de `utils/http_client.py`),
  `RetryPolicy`, `async_retry`, `RetryLogger` (de `utils/retry.py`) e a
  política de egress anti-SSRF (de `utils/_egress.py`).
- `tempest_common.lifecycle`: `ModelLifecycle` (de `utils/_lifecycle.py`).
- `tempest_common.text`: `FuzzyIndex`, `normalize_text`, `levenshtein` e o
  resto de `text/`.
- `tempest_common.utils`: `modify_dict`, `utcnow`, `to_utc`.
- `tempest_common.images`: `decode_image`, `ImageStream`,
  `TruncatedImageError` (de `utils/_image_decode.py`), com o Pillow no extra
  `[image]`.
- Guard `tests/test_no_framework_import_guard.py`: todo módulo importa num
  subprocesso que recusa `fastapi`, `starlette`, `sqlalchemy` e `alembic`.
- Site bilíngue (PT-BR + EN-US) com uma página por módulo e a referência.
