# tempest-common

> **Docs:** [PT-BR](https://mauriciobenjamin700.github.io/tempest-common/) · [EN-US](https://mauriciobenjamin700.github.io/tempest-common/en/)

Framework-free building blocks shared by the Tempest packages
(`tempest-fastapi-sdk` and `tempest-agents`). Depends only on `pydantic`,
`httpx`, `typing-extensions` and `tzdata`; no FastAPI, Starlette, SQLAlchemy
or Alembic — not even transitively, and the test suite proves it.

## Install

```bash
uv add tempest-common            # base: pydantic, httpx, tzdata
uv add "tempest-common[image]"   # + Pillow and segno, for tempest_common.images and .share
uv add "tempest-common[totp]"    # + pyotp and segno, for TOTPHelper
uv add "tempest-common[password]"  # + bcrypt, for PasswordUtils
uv add "tempest-common[jwt]"       # + PyJWT, for JWTUtils
uv add "tempest-common[oauth]"     # + PyJWT and cryptography, for OIDCTokenVerifier
uv add "tempest-common[redis]"     # + redis, for tempest_common.cache
uv add "tempest-common[s3]"        # + minio, for AsyncS3Client
uv add "tempest-common[storage-encryption]"  # + cryptography, for LocalObjectCipher
uv add "tempest-common[kurrentdb]" # + kurrentdbclient, for KurrentDBEventStore
uv add "tempest-common[storage-encryption]"  # + cryptography, for LocalObjectCipher and RSAWebhookSignatureVerifier
uv add "tempest-common[email]"     # + aiosmtplib and jinja2, for EmailUtils
uv add "tempest-common[pdf]"       # + weasyprint, jinja2, segno, for PdfRenderer
uv add "tempest-common[pdf-read]"  # + pypdf, for extract_pdf_text / read_pdf_pages
uv add "tempest-common[pdf-layout]" # + pdfplumber, for PdfExtractorEnum.LAYOUT
uv add "tempest-common[spreadsheet]" # + openpyxl, for SheetWriter / read_xlsx*
uv add "tempest-common[slides]"    # + weasyprint, jinja2, python-pptx, python-docx, markdown
uv add "tempest-common[slides-mermaid]" # + playwright, for render_mermaid=True (not in [all])
uv add "tempest-common[metrics]"   # + psutil and nvidia-ml-py, for MetricsUtils and the host probes
uv add "tempest-common[prometheus]" # + prometheus-client, for PrometheusSink
uv add "tempest-common[webpush]"   # + pywebpush and cryptography, for WebPushDispatcher
```

Python 3.12+. If you use `tempest-fastapi-sdk` you already have it, and the
SDK keeps exporting these names from its usual paths.

## What is in it

| Subpackage | Public names |
| --- | --- |
| `tempest_common.schemas` | `BaseSchema`, `BaseResponseSchema`, `PrimaryKeySchemaMixin`, `ActiveFlagSchemaMixin`, `TimestampSchemaMixin`, `ErrorResponseSchema`, `build_pagination_link_header` |
| `tempest_common.enums` | `BaseStrEnum`, `BaseIntEnum`, `LocaleEnum`, `normalize_locale_tag` |
| `tempest_common.context` | `request_id_ctx`, `get_request_id`, `set_request_id`, `clear_request_id` |
| `tempest_common.http` | `HTTPClient`, `CircuitOpenError`, `RetryPolicy`, `async_retry`, `RetryLogger`, `pin_public_address`, `is_public_address`, `NonPublicAddressError`, `system_resolver`, `tls_name_matches`, `form_encode`, `is_not_modified`, `if_range_allows`, `resolve_byte_range`, `ByteRange`, `RangeNotSatisfiableError`, `etag_matches`, ... |
| `tempest_common.lifecycle` | `ModelLifecycle`, `AsyncResourceLifecycle`, `spawn_background`, `run_periodically` |
| `tempest_common.text` | `FuzzyIndex`, `FuzzyMatch`, `normalize_text`, `tokenize`, `levenshtein`, `similarity`, `trigrams`, `to_snake_case`, ... |
| `tempest_common.utils` | `modify_dict`, `utcnow`, `to_utc`, `to_local`, `local_date`, `local_day_start`, `local_day_end`, `month_key`, `iso_week_key`, `format_local_date`, `format_local_time`, `format_local_datetime`, `timezone_for_uf`, `strict_types`, `typed`, `require_annotations`, `mask_url_password` |
| `tempest_common.logging` | `configure_logging`, `configure_root_once`, `reinitialize_logging`, `JSONFormatter`, `LogUtils`, ... |
| `tempest_common.redaction` | `RedactionPolicy`, `RedactionFilter`, `redact_capability_url`, `redact_request_url`, `register_credential_query_keys`, `make_sentry_before_send`, `mask_email`, `mask_person_name`, `mask_ip`, `hash_client_ip`, `init_sentry` (`[sentry]` extra), `describe_exception`, `safe_exc_info`, `register_exception_describer`, ... |
| `tempest_common.images` | `decode_image`, `strip_image_metadata`, `ImageStream`, `TruncatedImageError`, `ImageDecodeError`, `ImageTypeMismatchError`, `ImageFormatUnsupportedError`, `ImageTooLargeError` (`[image]` extra) |
| `tempest_common.security` | `constant_time_equal`, `generate_opaque_token`, `hash_opaque_token`, `verify_opaque_token`, `TOTPHelper`, `provisioning_qr_terminal`, `provisioning_qr_data_uri` (TOTP in the `[totp]` extra); `PasswordUtils` (`[password]` extra), `PasswordPolicy`, `check_password_policy`, `generate_password`, `JWTUtils` and `DeferredJWTUtils` (`[jwt]` extra), `token_type_allowed`, `token_amr`, `token_actor`, `ACCESS_TOKEN_TYPE`, `REFRESH_TOKEN_TYPE`, `token_deadline`, `check_vapid_subject`, `sign_path`, `verify_path`, `IdTokenSigner`, `WebhookSignatureVerifier`, `RSAWebhookSignatureVerifier` (`[storage-encryption]` extra), `AttemptThrottle`, `InMemoryThrottleBackend`, `login_throttle_key`, and their errors `PasswordTooLongError`, `InvalidTokenError`, `ExpiredTokenError`, `InvalidSignedURLError`, `ExpiredSignedURLError` |
| `tempest_common.email` | `EmailUtils`, `EmailAttachment`, `BulkEmailReport`, `FailedRecipient`, `EmailDeliveryError`, `register_bundled_templates` (`[email]` extra) |
| `tempest_common.testing` | `FakeEmailUtils`, `SentEmail` (`[email]` extra) |
| `tempest_common.money` | `parse_currency_br`, `format_currency_br`, `format_percent_br`, `format_quantity_br`, `quantize_money`, `openpix_fee_cents`, `split_net`, `allocate_cents`, `NetSplit`, ... |
| `tempest_common.introspection` | `accepts_keyword` |
| `tempest_common.br` | `CPFField`, `CNPJField`, `CPFOrCNPJField`, `CEPField`, `PhoneBRField`, `MobilePhoneBRField`, `PixKeyField`, `UFField`, `is_valid_cpf`, `normalize_cpf`, `cnpj_check_digits`, `format_cpf_cnpj`, `validate_pix_key`, `normalize_car_plate`, `BrazilianRedactionPolicy`, `mask_cpf_cnpj`, `mask_pix_key`, `parse_phone_br`, `UFEnum`, `RegionEnum`, `list_states`, `get_state`, `normalize_city`, ... |
| `tempest_common.errors` | `TempestError`, `InvalidInputError`, `UnauthorizedError`, `ForbiddenError`, `NotFoundError`, `ConflictError`, `PayloadTooLargeError`, `TooManyRequestsError`, `ErrorKindEnum`, `DEFAULT_ERRORS`, `ErrorFactory`, `make_error`, `register_error_factory`, `register_error_class`, `ValidationValueError` |
| `tempest_common.lazy` | `load_lazy_attribute` (PEP 562 lazy re-exports) |
| `tempest_common.mypy` | mypy plugin: `plugins = ["pydantic.mypy", "tempest_common.mypy"]` |
| `tempest_common.media` | `sniff_mime`, `SNIFFABLE_MIMETYPES`, `HEIC_BRANDS`, `HEIF_STRUCTURAL_BRANDS`, `guess_media_type`, `ImageMediaTypeEnum`, `XLSX_MEDIA_TYPE`, `DOCX_MEDIA_TYPE`, `PPTX_MEDIA_TYPE`, `InvalidFileTypeError`, `sniff_audio`, `canonical_audio_mime`, `SNIFFABLE_AUDIO_MIMETYPES` |
| `tempest_common.fields` | `CentsField`, `PercentField`, `SlugField`, `RawTextField`, `OptionalTextField`, `CollapsedStrField`, `PriceField`, `LocaleField`, `blank_text_as_none`, `collapse_whitespace`, `image_media_type_field`, `AllowedImageMediaTypes`, ... |
| `tempest_common.i18n` | `MessageCatalog`, `default_message_catalog`, `parse_accept_language`, `DEFAULT_LOCALE`, `VALIDATION_KEY_PREFIX` |
| `tempest_common.authz` | `PermissionRegistry`, `permission`, `has_perm`, `check_permission`, `default_registry`, `PermissionMixin`, `requires`, `register_user_type`, `register_denial_type`, `declared_guards`, `TempestPermissionError`, `GuardContractWarning`, ... |
| `tempest_common.flags` | `FeatureFlags`, `FeatureFlagBackend`, `MemoryFeatureFlagBackend`, `EnvFeatureFlagBackend`, `RedisFeatureFlagBackend`, `CompositeFeatureFlagBackend`, `coerce_flag` |
| `tempest_common.schemas` (paginação e busca) | `BasePaginationFilterSchema`, `BasePaginationSchema`, `CompactPaginationFilterSchema`, `CompactPaginationSchema`, `CursorPaginationFilterSchema`, `CursorPaginationSchema`, `SyncFilterSchema`, `SyncPaginationSchema`, `BaseSearchSchema`, `encode_cursor`, `decode_cursor`, `DEFAULT_MAX_PAGE_SIZE`, `DEFAULT_MAX_CURSOR_LIMIT`, `DEFAULT_MAX_SEARCH_TERM`, `OrderByNotAllowedError` |
| `tempest_common.eventsourcing` | `DomainEvent`, `EventRegistry`, `EventMetadata`, `RecordedEvent`, `AppendResult`, `Snapshot`, `StreamStateEnum`, `UnknownEventTypeError`, `EventStore`, `Aggregate`, `AggregateRepository`, `KurrentDBEventStore` (`[kurrentdb]` extra), `WrongExpectedVersionError`, `wrong_expected_version_error` |
| `tempest_common.cache` | `AsyncRedisManager`, `CacheInvalidator`, `cached`, `namespace_registry_key`, `tag_registry_key` (`[redis]` extra) |
| `tempest_common.security.oauth` | `GoogleOAuthClient`, `GitHubOAuthClient`, `OIDCProvider`, `OIDCTokenVerifier` (`[oauth]` extra), `OAuthUser`, `OAuthTokens`, `OAuthClient`, `OAuthAudienceVerifier`, `generate_oauth_state`, `OAuthError`, `OAuthProviderUnavailableError`, `OAuthTokenRejectedError`, `OAuthTokenAudienceMismatchError`, `OAuthAudienceUnverifiableError` |
| `tempest_common.storage` | `AsyncS3Client`, `BucketRoutedS3Client`, `BucketCredentialLike`, `DownloadableStore`, `ObjectStat`, `PutObjectItem`, `ObjectDeleteError`, `PresignedPost`, `LocalObjectStorageClient`, `LocalObjectCipher`, `LocalObjectNotFoundError`, `UploadStorage`, `LocalUploadStorage`, `S3UploadStorage`, `ObjectUploadStorage`, `UploadResult`, `SupportsWebViewLink`, `ObjectStorageClient`, `ReadableObjectStore`, `StoredPathLayout`, `StoredPathKind`, `check_object_key`, `copy_storage`, `StorageCopyReport`, `DirectoryObjectSource`, `StorageError`, `StorageUnavailableError`, `StorageObjectNotFoundError`, `StorageIntegrityError`, `IntegrationDisabledError`, `TusInvalidHeaderError`, `TusUpload`, `TusStore`, `LocalTusStore`, `S3TusStore`, `TusObjectClient` (`[s3]` and `[storage-encryption]` extras), `SubjectObjectStorage`, `SubjectStorageClient`, `SubjectErasureError`, `file_digest`, `object_digest`, `read_file_digest` |
| `tempest_common.pdf` | `PdfRenderer`, `AssetPolicy`, `AssetRefused`, `TemplateNotFound`, `PdfDecryptError`, `PdfExtractError`, `ReceiptDocument`, `QuoteDocument`, `ReportDocument`, `ContractDocument`, `VoucherDocument`, `qr_data_uri`, `extract_pdf_text`, `read_pdf_pages`, `format_cents`, `valor_por_extenso`, ... (lazy; `[pdf]`, `[pdf-read]`, `[pdf-layout]`) |
| `tempest_common.spreadsheet` | `SheetWriter`, `Column`, `Formula`, `SheetStyle`, `BR_CURRENCY_FORMAT`, `new_workbook`, `workbook_to_bytes`, `read_xlsx*`, `read_google_sheet*`, `InvalidSpreadsheetError`, `SheetNotFoundError`, `SpreadsheetRowError`, `SpreadsheetTooLargeError`, `GoogleSheetAccessError`, `GoogleSheetRowError`, ... (lazy; `.xlsx` in `[spreadsheet]`, CSV in base) |
| `tempest_common.slides` | `parse_slides`, `SlideDeck`, `SlideRenderer` (HTML, PDF, PPTX, DOCX, Markdown), `parse_answer_key`, `AnswerKey`, `AnswerKeyRenderer`, `SlideVocabulary`, `AnswerKeyVocabulary`, `MarkdownPdfRenderer`, `DEFAULT_MARKDOWN_CSS`, `ABNT_MARKDOWN_CSS`, `SlideSourceEmptyError`, `SlideSourceTooLargeError`, `MarkdownArchiveError`, ... (`[slides]`, `[slides-mermaid]`; the parsers and schemas in base) |
| `tempest_common.share` | `render_share_page`, `SharePreviewSchema`, `ShareCardRenderer`, `ShareCardSchema`, `ShareCardLineSchema`, `card_etag`, `ShareFrameRenderer`, `ShareFrameSchema`, `ShareFrameLayoutEnum`, `render_qr`, `MAX_QR_LOGO_FRACTION`, `require_absolute_http_url`, ... (drawing in `[image]`; the page and the schemas in base) |
| `tempest_common.status` | `StatusTransitions`, `InvalidStatusTransitionError` |
| `tempest_common.streak` | `StreakState`, `advance_streak`, `replay_streak`, `effective_streak`, `forgive_missed_days`, `calendar_days_between` |
| `tempest_common.metrics` | `MetricSink`, `FanOutSink`, `RecordingSink`, `PrometheusSink` (`[prometheus]` extra), `timed`, `instrument_layer`, `start_layer_timings`, `DependencyMetrics`, `RedisLatencyStore`, `LatencySummary`, `summarize_windows`, `estimate_percentile`, `LoopLagMonitor`, `ProductMetrics`, `PerformanceMetrics`, `RedisInfoProbe`, `MetricsUtils`, `HostResourceProbe`, `ProcessResourceProbe` (`[metrics]` extra), ... |
| `tempest_common.webpush` | `WebPushDispatcher` (`[webpush]` extra), `WebPushSubscriptionSchema`, `WebPushKeysSchema`, `WebPushPayloadSchema`, `WebPushActionSchema`, `WebPushError`, `WebPushGoneError`, `WebPushEndpointRefusedError`, `WebPushConfigurationError` |
| `tempest_common.alerts` | `AlertNotifier`, `EmailAlertChannel`, `AlertSchema`, `AlertSourceEnum`, `AppErrorSeverityEnum`, and the Protocols `AlertChannel`, `AdminMailer`, `AlertRecipientsProvider` |

The package root only exports `__version__`.

## Example

```python
import asyncio

import httpx

from tempest_common.http import HTTPClient, RetryPolicy
from tempest_common.schemas import BaseSchema


class OrderSchema(BaseSchema):
    id: int
    status: str


def handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"id": 1, "status": "paid", "extra": True})


async def main() -> None:
    async with HTTPClient(
        base_url="https://api.example.test",
        retry_policy=RetryPolicy(max_attempts=3),
        transport=httpx.MockTransport(handler),
    ) as client:
        response: httpx.Response = await client.get("/orders/1")
    order: OrderSchema = OrderSchema.model_validate(response.json())
    print(order.to_dict())  # {'id': 1, 'status': 'paid'}


asyncio.run(main())
```

## Development

```bash
make install      # uv sync --all-extras --group docs
make check        # ruff + format check + mypy --strict + pytest
make docs-build   # mkdocs build --strict (PT-BR + EN)
make smoke        # build the wheel and import it in a clean venv
```

Releases run locally (`make release`, `make publish`, `make docs-deploy`);
nothing in this repository depends on GitHub Actions. `make publish` takes
the PyPI token at a hidden prompt or as one line on stdin
(`<secret command> | make publish VERSION=X.Y.Z`), never from an exported
`UV_PUBLISH_TOKEN`, which it refuses; only the `uv publish` process
receives it.

## License

MIT
