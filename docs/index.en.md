---
description: "What tempest-common is, why it exists, and a map of the subpackages the SDK and tempest-agents share."
---

# tempest-common

**The framework-free building blocks the Tempest packages share.**

`tempest-fastapi-sdk` started as one library: base schema, HTTP client,
model lifecycle, agents, RAG — all bundled with FastAPI and SQLAlchemy.
Anyone who only wanted an agent in a Django project got FastAPI for free.

`tempest-common` splits off the part that **depends on no framework at all**.
It depends only on `pydantic`, `httpx`, `typing-extensions` and `tzdata`, and
it is the base that `tempest-fastapi-sdk` and `tempest-agents` import.

!!! info "You probably do not install this directly"
    `tempest-fastapi-sdk` users get `tempest-common` as a dependency, and the
    names keep coming from the usual paths
    (`tempest_fastapi_sdk.schemas.BaseSchema`, `tempest_fastapi_sdk.utils.HTTPClient`).
    Install `tempest-common` directly when the project is **not** FastAPI.

## What is in here

| Subpackage | What for |
| --- | --- |
| [`tempest_common.schemas`](schemas.md) | `BaseSchema`, the Pydantic base of every DTO, and the `BaseResponseSchema`, `ErrorResponseSchema` and `build_pagination_link_header` envelopes |
| [`tempest_common.enums`](enums.md) | `BaseStrEnum`, `BaseIntEnum`, `LocaleEnum` |
| [`tempest_common.context`](context.md) | the request-id `ContextVar` |
| [`tempest_common.http`](http.md) | `HTTPClient`, `RetryPolicy`, `async_retry`, the SSRF guard and `form_encode` |
| [`tempest_common.lifecycle`](lifecycle.md) | `ModelLifecycle` and `AsyncResourceLifecycle`: in-memory models and async resources with `async with`; and the [background tasks](background.md): `spawn_background` and `run_periodically` |
| [`tempest_common.text`](text.md) | normalization, edit distance and typo-tolerant lookup |
| [`tempest_common.utils`](utils.md) | `modify_dict`, `utcnow`, `to_utc`, `mask_url_password`, and the [local dates](dates.md): `local_date`, `local_day_start`, `month_key`, `format_local_datetime`, `timezone_for_uf`...; and the [runtime types](runtime-types.md): `strict_types`, `typed`, `require_annotations` |
| [`tempest_common.logging`](logging.md) | JSON logs with the request id, one rotating file per level, `LogUtils` |
| [`tempest_common.redaction`](redaction.md) | `RedactionPolicy`, `RedactionFilter`, `redact_request_url`, the Sentry `before_send` and `init_sentry` (`[sentry]` extra), [display masks](masking.md), [IP hashing](client-ip.md) and `describe_exception` / `safe_exc_info` to log an exception without the data that caused it |
| [`tempest_common.images`](images.md) | `decode_image`, which refuses a truncated image, and `strip_image_metadata`, which drops GPS and EXIF (`[image]` extra) |
| [`tempest_common.security`](security.md) | `constant_time_equal`, opaque tokens and `TOTPHelper` (TOTP in the `[totp]` extra); [passwords](passwords.md) (`PasswordUtils` in the `[password]` extra), [JWT](jwt.md) (`JWTUtils` in the `[jwt]` extra), [signed URLs](signed-urls.md), [signed ids](signed-ids.md), the [webhook signature](webhooks.md) and the [attempt throttle](throttle.md) |
| [`tempest_common.email`](email.md) | `EmailUtils`: SMTP with attachments, bulk sending and templates per language (`[email]` extra); `FakeEmailUtils` in `tempest_common.testing` |
| [`tempest_common.money`](money.md) | `parse_currency_br`, `format_currency_br`, `openpix_fee_cents`, `split_net`, `allocate_cents` |
| [`tempest_common.introspection`](introspection.md) | `accepts_keyword` |
| [`tempest_common.br`](br.md) | validated CPF, CNPJ, CEP, phone, vehicle plate and PIX, plus Brazil's states and municipalities, offline |
| [`tempest_common.errors`](errors.md) | `TempestError` and the framework-free 4xx categories, `make_error` with a process-wide registry, and `ValidationValueError` |
| [`tempest_common.lazy`](lazy.md) | `load_lazy_attribute`, the PEP 562 `__getattr__` for re-exporting without importing too early |
| [`tempest_common.mypy`](mypy.md) | mypy plugin: an enum field of a `use_enum_values` model reads as its value |
| [`tempest_common.media`](media.md) | `sniff_mime`, `sniff_audio`, `guess_media_type` and `ImageMediaTypeEnum`: a file's type from its bytes and its name |
| [`tempest_common.fields`](fields.md) | `CentsField`, `PercentField`, `SlugField`, `RawTextField`, `OptionalTextField`, `CollapsedStrField`, `LocaleField`, `image_media_type_field`... |
| [`tempest_common.i18n`](i18n.md) | `MessageCatalog`, `default_message_catalog` (PT-BR + EN-US) and `parse_accept_language` |
| [`tempest_common.authz`](authz.md) | `PermissionRegistry`, `has_perm`, `check_permission` and the `@requires` guard decorator, at any layer |
| [`tempest_common.flags`](flags.md) | `FeatureFlags` over layered memory, environment-variable and Redis backends |
| [`tempest_common.schemas`](pagination.md) (pagination and search) | `BasePaginationFilterSchema`, `CursorPaginationFilterSchema`, `SyncFilterSchema`, `BaseSearchSchema`, the envelopes, `encode_cursor`/`decode_cursor` and `OrderByNotAllowedError` |
| [`tempest_common.eventsourcing`](eventsourcing.md) | `DomainEvent`, `EventRegistry`, the `EventStore` protocol, `Aggregate`/`AggregateRepository`, `WrongExpectedVersionError` and `KurrentDBEventStore` (`[kurrentdb]` extra) |
| [`tempest_common.cache`](cache.md) | `AsyncRedisManager` (over `AsyncResourceLifecycle`), `@cached` and `CacheInvalidator` (`[redis]` extra) |
| [`tempest_common.security.oauth`](oauth.md) | `GoogleOAuthClient`, `GitHubOAuthClient`, `OIDCProvider` and offline verification of a realm's token with `OIDCTokenVerifier` (`[oauth]` extra) |
| [`tempest_common.storage`](storage.md) | `AsyncS3Client`, `BucketRoutedS3Client` (`[s3]` extra), `LocalObjectStorageClient` (encryption in `[storage-encryption]`), `ObjectStorageClient` (the protocol of both), `UploadStorage` (`LocalUploadStorage`, `S3UploadStorage`, `ObjectUploadStorage`), `StoredPathLayout`, `copy_storage`, `SubjectObjectStorage`, `file_digest`/`object_digest` and `tus` |
| [`tempest_common.pdf`](pdf.md) | PDF generation and reading (`PdfRenderer`, bundled templates, `AssetPolicy`, `qr_data_uri`, `extract_pdf_text`, `read_pdf_pages`) in `[pdf]`, `[pdf-read]` and `[pdf-layout]` |
| [`tempest_common.spreadsheet`](spreadsheet.md) | `.xlsx` writing and reading (`SheetWriter`, `read_xlsx*` in `[spreadsheet]`) and public Google Sheets (CSV in base) |
| [`tempest_common.slides`](slides.md) | structured text turned into a deck or an answer key (HTML, PDF, PPTX, DOCX, Markdown), and Markdown turned into PDF, in `[slides]` and `[slides-mermaid]` |
| [`tempest_common.share`](share.md) | link previews: the Open Graph page (`render_share_page`, in base), the PNG card, QR codes with a logo and a frame to post (`[image]` extra) |
| [`tempest_common.status`](status.md) | `StatusTransitions`: the table of allowed status changes, with the check and the next options |
| [`tempest_common.streak`](streak.md) | streak of active days with monthly forgiveness, in pure functions: `StreakState`, `advance_streak`, `replay_streak`, `effective_streak` |
| [`tempest_common.metrics`](metrics.md) | `MetricSink` and the sinks ([Prometheus](metrics.md#prometheus) in the `[prometheus]` extra), [`timed`](timing.md), `DependencyMetrics`, [`RedisLatencyStore`](latency-store.md), [`LoopLagMonitor`](loop-lag.md), [`ProductMetrics`](product-metrics.md) and [the host readings](host-metrics.md) (`[metrics]` extra) |
| [`tempest_common.webpush`](webpush.md) | `WebPushDispatcher` (`[webpush]` extra), which notifies the browser and says which subscriptions to delete, and the subscription and notification schemas |
| [`tempest_common.alerts`](alerts.md) | `AlertNotifier`, `EmailAlertChannel`, `AlertSchema` and the channel, mailer and recipients Protocols: one alert per defect per window |

The package root only carries `__version__`: every public name comes from
its subpackage.

## Recap

- `tempest-common` = the part without FastAPI and without SQLAlchemy.
- Minimal base: `pydantic` + `httpx`. Pillow and segno only in the `[image]` extra.
- Minimal base: `pydantic`, `httpx`, `typing-extensions` and `tzdata`. Pillow only in the `[image]` extra.
- Next step: [Installation](installation.md).
