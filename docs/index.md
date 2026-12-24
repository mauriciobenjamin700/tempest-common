---
description: "O que é o tempest-common, por que ele existe e o mapa dos subpacotes compartilhados pelo SDK e pelo tempest-agents."
---

# tempest-common

**Os blocos sem framework que os pacotes Tempest compartilham.**

O `tempest-fastapi-sdk` nasceu como uma biblioteca só: schema base, cliente
HTTP, ciclo de vida de modelo, agentes, RAG — tudo junto com o FastAPI e o
SQLAlchemy. Quem só queria um agente num projeto Django levava o FastAPI de
brinde.

O `tempest-common` separa a parte que **não depende de framework nenhum**. Ele
depende só de `pydantic`, `httpx`, `typing-extensions` e `tzdata`, e é a base
que o `tempest-fastapi-sdk` e o `tempest-agents` importam.

!!! info "Você provavelmente não instala isto direto"
    Quem usa o `tempest-fastapi-sdk` recebe o `tempest-common` como
    dependência, e os nomes continuam saindo dos caminhos de sempre
    (`tempest_fastapi_sdk.schemas.BaseSchema`, `tempest_fastapi_sdk.utils.HTTPClient`).
    Instale o `tempest-common` direto quando o projeto **não** é FastAPI.

## O que tem aqui

| Subpacote | Para quê |
| --- | --- |
| [`tempest_common.schemas`](schemas.md) | `BaseSchema`, a base Pydantic de todo DTO, e os envelopes `BaseResponseSchema`, `ErrorResponseSchema` e `build_pagination_link_header` |
| [`tempest_common.enums`](enums.md) | `BaseStrEnum`, `BaseIntEnum`, `LocaleEnum` |
| [`tempest_common.context`](context.md) | o `ContextVar` do request id |
| [`tempest_common.http`](http.md) | `HTTPClient`, `RetryPolicy`, `async_retry`, a proteção anti-SSRF e `form_encode` |
| [`tempest_common.lifecycle`](lifecycle.md) | `ModelLifecycle` e `AsyncResourceLifecycle`: modelos em memória e recursos assíncronos com `async with`; e as [tarefas em segundo plano](background.md): `spawn_background` e `run_periodically` |
| [`tempest_common.text`](text.md) | normalização, distância de edição e busca tolerante a erro de digitação |
| [`tempest_common.utils`](utils.md) | `modify_dict`, `utcnow`, `to_utc`, `mask_url_password`, e as [datas no fuso local](dates.md): `local_date`, `local_day_start`, `month_key`, `format_local_datetime`, `timezone_for_uf`...; e a [tipagem em runtime](runtime-types.md): `strict_types`, `typed`, `require_annotations` |
| [`tempest_common.logging`](logging.md) | log JSON com request id, um arquivo por nível com rotação, `LogUtils` |
| [`tempest_common.redaction`](redaction.md) | `RedactionPolicy`, `RedactionFilter`, `redact_request_url`, o `before_send` e o `init_sentry` do Sentry (extra `[sentry]`), [máscara de exibição](masking.md), [hash de IP](client-ip.md) e `describe_exception` / `safe_exc_info` para logar uma exceção sem o dado que a causou |
| [`tempest_common.images`](images.md) | `decode_image`, que recusa imagem truncada, e `strip_image_metadata`, que tira GPS e EXIF (extra `[image]`) |
| [`tempest_common.security`](security.md) | `constant_time_equal`, tokens opacos e `TOTPHelper` (TOTP no extra `[totp]`); [senhas](passwords.md) (`PasswordUtils` no extra `[password]`), [JWT](jwt.md) (`JWTUtils` no extra `[jwt]`), [URLs assinadas](signed-urls.md), [ids assinados](signed-ids.md), a [assinatura de webhook](webhooks.md) e o [limite de tentativas](throttle.md) |
| [`tempest_common.email`](email.md) | `EmailUtils`: SMTP com anexos, envio em lote e templates por idioma (extra `[email]`); `FakeEmailUtils` em `tempest_common.testing` |
| [`tempest_common.money`](money.md) | `parse_currency_br`, `format_currency_br`, `openpix_fee_cents`, `split_net`, `allocate_cents` |
| [`tempest_common.introspection`](introspection.md) | `accepts_keyword` |
| [`tempest_common.br`](br.md) | CPF, CNPJ, CEP, telefone, placa e PIX validados, e os estados e municípios do Brasil, offline |
| [`tempest_common.errors`](errors.md) | `TempestError` e as categorias 4xx sem framework, `make_error` com registro por processo, e o `ValidationValueError` |
| [`tempest_common.lazy`](lazy.md) | `load_lazy_attribute`, o `__getattr__` da PEP 562 para reexportar sem importar antes da hora |
| [`tempest_common.mypy`](mypy.md) | plugin do mypy: campo enum de model com `use_enum_values` lido como o valor |
| [`tempest_common.media`](media.md) | `sniff_mime`, `sniff_audio`, `guess_media_type` e `ImageMediaTypeEnum`: o tipo do arquivo pelos bytes e pelo nome |
| [`tempest_common.fields`](fields.md) | `CentsField`, `PercentField`, `SlugField`, `RawTextField`, `OptionalTextField`, `CollapsedStrField`, `LocaleField`, `image_media_type_field`... |
| [`tempest_common.i18n`](i18n.md) | `MessageCatalog`, `default_message_catalog` (PT-BR + EN-US) e `parse_accept_language` |
| [`tempest_common.authz`](authz.md) | `PermissionRegistry`, `has_perm`, `check_permission` e o decorador `@requires` com guards, em qualquer camada |
| [`tempest_common.flags`](flags.md) | `FeatureFlags` sobre backends de memória, variável de ambiente e Redis, em camadas |
| [`tempest_common.schemas`](pagination.md) (paginação e busca) | `BasePaginationFilterSchema`, `CursorPaginationFilterSchema`, `SyncFilterSchema`, `BaseSearchSchema`, os envelopes, `encode_cursor`/`decode_cursor` e `OrderByNotAllowedError` |
| [`tempest_common.eventsourcing`](eventsourcing.md) | `DomainEvent`, `EventRegistry`, o protocolo `EventStore`, `Aggregate`/`AggregateRepository`, `WrongExpectedVersionError` e `KurrentDBEventStore` (extra `[kurrentdb]`) |
| [`tempest_common.cache`](cache.md) | `AsyncRedisManager` (sobre `AsyncResourceLifecycle`), `@cached` e `CacheInvalidator` (extra `[redis]`) |
| [`tempest_common.security.oauth`](oauth.md) | `GoogleOAuthClient`, `GitHubOAuthClient`, `OIDCProvider` e a verificação offline do token do realm com `OIDCTokenVerifier` (extra `[oauth]`) |
| [`tempest_common.storage`](storage.md) | `AsyncS3Client`, `BucketRoutedS3Client` (extra `[s3]`), `LocalObjectStorageClient` (criptografia no extra `[storage-encryption]`), `ObjectStorageClient` (o protocolo dos dois), `UploadStorage` (`LocalUploadStorage`, `S3UploadStorage`, `ObjectUploadStorage`), `StoredPathLayout`, `copy_storage`, `SubjectObjectStorage`, `file_digest`/`object_digest` e `tus` |
| [`tempest_common.pdf`](pdf.md) | geração e leitura de PDF (`PdfRenderer`, templates embutidos, `AssetPolicy`, `qr_data_uri`, `extract_pdf_text`, `read_pdf_pages`) nos extras `[pdf]`, `[pdf-read]` e `[pdf-layout]` |
| [`tempest_common.spreadsheet`](spreadsheet.md) | escrita e leitura de `.xlsx` (`SheetWriter`, `read_xlsx*` no extra `[spreadsheet]`) e Google Sheets públicos (CSV na base) |
| [`tempest_common.slides`](slides.md) | texto estruturado vira apresentação ou gabarito (HTML, PDF, PPTX, DOCX, Markdown), e Markdown vira PDF, nos extras `[slides]` e `[slides-mermaid]` |
| [`tempest_common.share`](share.md) | prévia de link: página Open Graph (`render_share_page`, na base), card PNG, QR Code com logo e moldura para postar (extra `[image]`) |
| [`tempest_common.status`](status.md) | `StatusTransitions`: a tabela de mudanças de status permitidas, com a conferência e as próximas opções |
| [`tempest_common.streak`](streak.md) | sequência de dias com perdão mensal, em funções puras: `StreakState`, `advance_streak`, `replay_streak`, `effective_streak` |
| [`tempest_common.metrics`](metrics.md) | `MetricSink` e os sinks ([Prometheus](metrics.md#prometheus) no extra `[prometheus]`), [`timed`](timing.md), `DependencyMetrics`, [`RedisLatencyStore`](latency-store.md), [`LoopLagMonitor`](loop-lag.md), [`ProductMetrics`](product-metrics.md) e [as leituras do host](host-metrics.md) (extra `[metrics]`) |
| [`tempest_common.webpush`](webpush.md) | `WebPushDispatcher` (extra `[webpush]`), que envia notificação ao navegador e diz quais inscrições apagar, e os schemas da inscrição e da notificação |
| [`tempest_common.alerts`](alerts.md) | `AlertNotifier`, `EmailAlertChannel`, `AlertSchema` e os Protocols de canal, mailer e destinatários: um alerta por defeito por janela |

A raiz do pacote só tem `__version__`: todo nome público sai do subpacote.

## Recapitulando

- `tempest-common` = a parte sem FastAPI e sem SQLAlchemy.
- Base mínima: `pydantic` + `httpx`. Pillow e segno só no extra `[image]`.
- Base mínima: `pydantic`, `httpx`, `typing-extensions` e `tzdata`. Pillow só no extra `[image]`.
- Próximo passo: [Instalação](installation.md).
