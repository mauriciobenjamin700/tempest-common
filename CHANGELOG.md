# Changelog

Todas as mudanças relevantes deste pacote. O formato segue o
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o versionamento,
o [SemVer](https://semver.org/lang/pt-BR/).

## [Unreleased]

## [0.12.0] — 2026-12-30

### Adicionado

- `ProductMetrics(..., strict=True)` (e `strict=` por chamada em `count`, `unique`,
  `journey` e `batch`) propaga falhas de escrita do Redis em vez de apenas logar;
  `ProductMetrics.batch()` (`ProductMetricsBatch`) envia várias escritas num único
  `EVAL` atômico (mauriciobenjamin700/tempest-fastapi-sdk#1316).
- `generate_password(..., exclude_ambiguous=True)` omite caracteres visualmente
  ambíguos (`I`, `l`, `1`, `O`, `0`) mantendo a geração segura e compatível com
  `check_password_policy` (mauriciobenjamin700/tempest-fastapi-sdk#1321).

## [0.11.0] — 2026-12-26

### Adicionado

- `AttemptThrottle.blocked(prefix=, max_keys=)` lista as chaves sem orçamento
  (`BlockedKey`), sobre Redis e sobre o `InMemoryThrottleBackend`, que ganhou
  `scan_iter`; `AttemptThrottle.process_local` diz se a contagem é só deste
  processo; `glob_escape` escapa texto para o `MATCH` do Redis
  (mauriciobenjamin700/tempest-fastapi-sdk#1298).

## [0.10.0] — 2026-12-26

### Adicionado

- `validate_pix_key(..., ambiguous_phone="refuse")` recusa, com o código
  `AMBIGUOUS_PIX_PHONE_KEY`, o telefone digitado sem `+55` que também é um CPF
  válido. O padrão continua sendo o tipo declarado
  (mauriciobenjamin700/tempest-fastapi-sdk#1286).
- `ProductMetrics.count(..., amount=N)` soma N numa chamada só
  (mauriciobenjamin700/tempest-fastapi-sdk#1291).
- `StoredPathLayout.find_kind(path)` devolve `None` para o que não é do layout,
  e `find_missing(paths, skip_unmatched=True)` ignora esse valor
  (mauriciobenjamin700/tempest-fastapi-sdk#1293).
- `CREDENTIAL_QUERY_TEXT_PATTERN` e `TEXT_CREDENTIAL_QUERY_KEYS`, em
  `tempest_common.redaction`.

### Corrigido

- O `RedactionPolicy` padrão esconde o valor de `?ticket=`, de `?key=` e dos
  nomes dados a `register_credential_query_keys` numa URL citada no texto do log
  (mauriciobenjamin700/tempest-fastapi-sdk#1287).
- `validate_pix_key` com o tipo `PHONE` recusa telefone fixo: chave PIX de
  telefone é celular (mauriciobenjamin700/tempest-fastapi-sdk#1286).
- O exemplo de `page_size` e de `limit` que passa do teto da subclasse sai do
  JSON Schema (mauriciobenjamin700/tempest-fastapi-sdk#1285).

## [0.9.0] — 2026-12-25

### Adicionado

- `mask_person_name(..., keep_single_name=True)` mostra inteiro o nome de uma
  palavra só, para quem confere com um documento. O padrão continua sendo a
  inicial (`M***`).

## [0.8.0] — 2026-12-25

### Adicionado

- `copy_storage(..., compare_content=True)` lê os dois lados de cada objeto de
  mesmo tamanho e copia de novo o que tiver outro SHA-256. Com `dry_run=True`,
  vira auditoria: nada é gravado e `copied` lista o que falta ou difere
  (mauriciobenjamin700/tempest-fastapi-sdk#1247).
- `StoredPathLayout.ensure_buckets()` cria os buckets dos tipos declarados que
  ainda não existem e devolve os que criou, para o início do serviço
  (mauriciobenjamin700/tempest-fastapi-sdk#1213).

### Alterado

- O erro que interrompe o `copy_storage` traz uma nota com a chave do objeto em
  que ele parou, visível na última linha do traceback
  (mauriciobenjamin700/tempest-fastapi-sdk#1247).
- `copy_storage` copia uma vez só o objeto do S3 gravado com
  `Content-Encoding: gzip`: nas execuções seguintes, compara o conteúdo em vez do
  tamanho, que nunca batia
  (mauriciobenjamin700/tempest-fastapi-sdk#1247).

### Corrigido

- `copy_storage` não deixa mais no destino um objeto que não conferiu. Quando a
  leitura de volta falhava, a cópia ficava lá e a execução seguinte a pulava por
  ter o tamanho certo; agora ela é apagada
  (mauriciobenjamin700/tempest-fastapi-sdk#1247).
- `copy_storage` levanta `StorageIntegrityError` quando a origem entrega um número
  de bytes diferente do tamanho do objeto. Antes, a cópia cortada contava como
  boa (mauriciobenjamin700/tempest-fastapi-sdk#1247).
- `copy_storage` com um `source_bucket` que não existe no S3 não cria mais o
  bucket vazio no destino antes de falhar
  (mauriciobenjamin700/tempest-fastapi-sdk#1247).
- `AsyncS3Client.stat_object` devolve o metadado `owner` como `owner` também atrás
  de um proxy que reescreve o cabeçalho para `X-Amz-Meta-Owner`, como o Caddy.
  Antes, a chave vinha com o prefixo inteiro, e o `copy_storage` a gravava assim
  no destino (mauriciobenjamin700/tempest-fastapi-sdk#1247).
- `AsyncS3Client.ensure_bucket` chamado por vários processos ao mesmo tempo
  responde `True` para o que criou o bucket e `False` para os outros, como o
  client local. Antes, quem perdia a corrida recebia `StorageError` (502) com
  `s3_code="BucketAlreadyOwnedByYou"`: de oito processos chamando juntos, um
  criava o bucket e sete recebiam o erro
  (mauriciobenjamin700/tempest-fastapi-sdk#1245).

### Segurança

- `check_object_key`, e com ele o `StoredPathLayout`, recusa o nome que vira
  travessia, barra ou caractere de controle quando alguém o decodifica como URL,
  uma ou mais vezes: `%2e%2e%2fsegredo`, `a%2fb`, `a%00b`, `%252e%252e%252fx`. Um
  nome codificado inofensivo, como `foto%20da%20mae.png`, continua aceito. Se o
  banco já guarda um caminho desses, `key_of`, `link` e `find_missing` passam a
  levantar `ValueError` para ele (mauriciobenjamin700/tempest-fastapi-sdk#1213).

## [0.7.1] — 2026-12-24

A 0.7.0 não foi ao PyPI: quem vem da 0.6.0 recebe nesta versão também tudo o
que está na seção 0.7.0 do `CHANGELOG.md`.

### Adicionado

- `tempest_common.text.normalize_unicode(text, form="NFC")` e
  `MAX_COMBINING_RUN`: `unicodedata.normalize` com a sequência de marcas
  combinantes cortada em 30, o limite do Stream-Safe Text Format (UAX #15). O
  resultado é o da função padrão para todo code point do Unicode, nas quatro
  formas (`tests/text/test_normalize_unicode.py`).

### Corrigido

- Texto com uma letra seguida de milhares de acentos avulsos não trava mais o
  processo. No Python 3.12 e no 3.13, `unicodedata.normalize` é quadrático nesse
  caso: 32 000 marcas levam um segundo. `strip_accents`, `normalize_text`,
  `tokenize`, a comparação de cidade (`is_valid_city`, `normalize_city`),
  `mask_person_name` e `sanitize_upload_filename` recebiam o texto inteiro. O
  Python 3.14 não tem o problema.

## [0.7.0] — 2026-12-24

### Adicionado

- CNPJ alfanumérico (#30), o formato que a Receita Federal emite desde julho
  de 2026: `CNPJ_PATTERN`, `CPF_CNPJ_PATTERN`, `is_valid_cnpj`,
  `is_valid_cpf_cnpj`, `normalize_cnpj`, `normalize_cpf_cnpj`,
  `detect_pix_key_type`, `is_valid_pix_key`, `normalize_pix_key`, os campos
  `CNPJField`, `CPFOrCNPJField` e `PixKeyField`, e o `format_document` do PDF
  aceitam `12.ABC.345/01DE-35` e devolvem `12ABC34501DE35`. Letra minúscula é
  aceita na entrada e sai maiúscula. O CNPJ só numérico tem o mesmo resultado
  de antes: `tests/br/test_cnpj_alphanumeric.py` compara com o cálculo da
  0.6.0 em 10 000 números.
- `cnpj_check_digits(base)` calcula os dois dígitos de uma base de 12
  posições, pela regra do manual da Receita, e
  `generate_cnpj(alphanumeric=..., rng=...)` monta um CNPJ válido para teste.
- `BrazilianRedactionPolicy` e `mask_pix_key` em `tempest_common.br` (#22),
  vindos do `tempest-fastapi-sdk` (`core/br_redaction.py` e
  `wallet/manual_payout.py`) com os mesmos nomes. A política passa a esconder
  também o CNPJ alfanumérico digitado em minúsculas, quando o dígito
  verificador confere (#30).
- `format_cpf_cnpj` valida e devolve `529.982.247-25`, `11.222.333/0001-81` ou
  `12.ABC.345/01DE-35` (tempest-fastapi-sdk#1219).
- `validate_pix_key(key, declared_type)`: com o tipo declarado, ele vence
  quando o valor é válido para ele. `52998224725` declarado como telefone vira
  `+5552998224725`; declarado como CPF, ou sem tipo, continua CPF
  (tempest-fastapi-sdk#1219).
- Placa de veículo: `is_valid_car_plate`, `normalize_car_plate`,
  `CarPlateField` e `CAR_PLATE_PATTERN`. A antiga sai `ABC-1234` e a Mercosul
  `ABC1D23`; o erro tem o código `INVALID_CAR_PLATE`, traduzido no catálogo
  PT-BR e EN-US (tempest-fastapi-sdk#1219).
- Máscaras de exibição (tempest-fastapi-sdk#1199): `mask_email`,
  `mask_person_name` e `mask_ip` em `tempest_common.redaction`, e
  `mask_cpf_cnpj` em `tempest_common.br`. Valor vazio, `None` ou malformado
  vira `***` (`DISPLAY_MASK`), sem exceção. A página Máscara de exibição diz
  quando usar a máscara e quando usar a `RedactionPolicy`.
- `normalize_client_ip` e `hash_client_ip` em `tempest_common.redaction`
  (tempest-fastapi-sdk#1216): contar visitante sem guardar o IP. O IPv6 é
  cortado em `/64`, e a chave do HMAC é derivada do segredo e da finalidade.
- `allocate_cents(total_cents, weights)` em `tempest_common.money`
  (tempest-fastapi-sdk#1214): rateio por peso pelo método do maior resto. A
  soma é sempre o total, e o empate vai para o item anterior.
- `tempest_common.slides` (#25), vindo do `tempest-fastapi-sdk`: o texto
  estruturado de uma aula vira `SlideDeck` (`parse_slides`) e sai em HTML,
  PDF, PPTX, DOCX e Markdown (`SlideRenderer`); gabarito
  (`parse_answer_key`, `AnswerKeyRenderer`); e Markdown, solto ou em `.zip`,
  vira PDF (`MarkdownPdfRenderer`), com diagramas Mermaid opcionais. Nomes
  públicos, assinaturas e saída iguais aos do SDK 1.9.0. As três exceções
  (`SlideSourceEmptyError`, `SlideSourceTooLargeError`,
  `MarkdownArchiveError`) são `TempestError` construídos por `make_error`,
  com os mesmos `code`, status, mensagem e `details`; o construtor delas
  passa a ser o de `TempestError`. Extras novos: `[slides]` e
  `[slides-mermaid]` (este fora do `[all]`).
- `tempest_common.share` (#26), vindo do `tempest-fastapi-sdk`: a página Open
  Graph (`render_share_page`, `SharePreviewSchema`), o card PNG 1200×630
  (`ShareCardRenderer`), o QR Code com logo (`render_qr`) e a moldura para
  postar (`ShareFrameRenderer`). Nomes públicos, assinaturas e saída iguais
  aos do SDK 1.9.0; `card_etag` e `require_absolute_http_url` também saem do
  `__all__`, porque o router (`make_share_router`), que fica no SDK, precisa
  deles. O extra `[image]` passa a trazer o `segno`, como o do SDK.
- `form_encode` em `tempest_common.http` (#28): achata um corpo aninhado em
  campos com colchete (`items[0][price]=...`), o formato que a Stripe lê em
  `data=`. Copiado do `tempest-fastapi-sdk` 1.9.0 com a mesma assinatura;
  `None` some em vez de virar `""`.
- `WebhookSignatureVerifier` (HMAC) e `RSAWebhookSignatureVerifier` (RSA
  `PKCS1v15`, `cryptography` do extra `[storage-encryption]`) em
  `tempest_common.security` (#27): `verify(body, signature)` sobre o corpo
  cru, sem framework. Copiados do `tempest-fastapi-sdk` 1.9.0 com as mesmas
  assinaturas; o `.dependency()` do FastAPI fica no SDK. Página nova
  Webhooks.
- `tempest_common.metrics` (#19), copiado do `tempest-fastapi-sdk` 1.9.0 com os
  mesmos nomes públicos e assinaturas: `MetricSink`, `FanOutSink`,
  `RecordingSink`, `PrometheusSink`, `DependencyMetrics`, `RedisLatencyStore`,
  `LatencySummary`, `summarize_windows`, `estimate_percentile`,
  `PerformanceMetrics`, `HostResourceProbe`, `ProcessResourceProbe`,
  `RedisInfoProbe`; `timed`, `instrument_layer`, `start_layer_timings` e o resto
  de `core.timing`; `LoopLagMonitor` (`core.loop_lag`); e `MetricsUtils` com as
  dataclasses de `utils.metrics`. Extras novos `[metrics]` (`psutil`,
  `nvidia-ml-py`) e `[prometheus]` (`prometheus-client`), com os pisos do SDK.
  `import tempest_common.metrics` não importa nenhum deles, nem `redis`, `httpx`
  ou `opentelemetry` (`tests/metrics/test_import_surface.py`). Os loggers que
  levavam o caminho do módulo passam a `tempest_common.metrics.probes` e
  `tempest_common.metrics.system`; `tempest.metrics`, `tempest.timing` e
  `tempest.loop_lag` não mudam. Ficam no SDK os middlewares, as rotas,
  `PoolMetrics` e o `LatencyRollup`. Páginas bilíngues Métricas, Tempo por
  camada, Latência no Redis, Métricas do host e Atraso do event loop.
- `summarize_steps(windows, step_seconds)` agrupa janelas por passo alinhado à
  época (era um laço no `RedisLatencyStore.series` e outro igual no
  `LatencyRollup` do SDK), e `canonical_labels_hash` vem de
  `tempest_fastapi_sdk.metrics.rollup` com o mesmo digest.
- `ProductMetrics` (tempest-fastapi-sdk#1217): métrica de produto no Redis, uma
  chave por dia. `count` soma, `unique` conta membros diferentes por HyperLogLog
  e `journey` marca a etapa de um funil; `counts`/`uniques` devolvem uma
  `DailySeries` (`days`, `total` e `points`) e `funnel`, um `FunnelStep` por
  etapa. Cada chave expira no fim do dia mais `retention_days`, no mesmo script da
  escrita. Escrita que falha é registrada em `tempest.metrics`; leitura que falha
  levanta. O membro e a sessão devem chegar anonimizados. Página bilíngue Métricas
  de produto.
- `tempest_common.alerts` (#23), copiado do `tempest-fastapi-sdk` 1.9.0 com os
  mesmos nomes públicos e assinaturas: `AlertNotifier` (um alerta por
  `fingerprint` por janela, teto por origem, contagem em memória quando o backend
  falha, nunca levanta exceção), `EmailAlertChannel`, `AlertSchema`,
  `AlertSourceEnum`, os Protocols `AlertChannel`, `AdminMailer` e
  `AlertRecipientsProvider`, e o conteúdo de `core.alerting`
  (`AppErrorSeverityEnum` e os `DEFAULT_ALERT_*`). O logger passa de
  `tempest_fastapi_sdk.alerts` a `tempest_common.alerts`. Ficam no SDK
  `builders.py` e `recipients.py`. Página bilíngue Alertas.
- `SubjectObjectStorage`, `SubjectStorageClient` e `SubjectErasureError` em
  `tempest_common.storage`, copiados do `tempest_fastapi_sdk.privacy` 1.9.0
  (#24).
- `KurrentDBEventStore` e `SNAPSHOT_EVENT_TYPE` em
  `tempest_common.eventsourcing` (extra novo `[kurrentdb]`:
  `kurrentdbclient>=1.3.0`), do `tempest_fastapi_sdk.eventsourcing`. O
  conflito de versão sai por `wrong_expected_version_error`, e `from_uri` sem
  o extra levanta `ImportError` citando `tempest-common[kurrentdb]` (#24).
- `file_digest` e `object_digest` em `tempest_common.storage`, do
  `tempest_fastapi_sdk.artifacts`, e `read_file_digest`, o nome público do
  antigo `_read_file_digest`: síncrona e sem cache, para arquivo que muda.
  `object_digest` aceita qualquer `DownloadableStore` (#22).
- `tempest_common.media.sniff_audio`, `canonical_audio_mime` e
  `SNIFFABLE_AUDIO_MIMETYPES`: WAV, Ogg, WebM, MP4/M4A, MP3 (ID3v2 e quadro),
  AAC em ADTS, AMR e AMR-WB. É opt-in: o `sniff_mime` não mudou
  (tempest-fastapi-sdk#1226).
- `make test-docker` roda os testes marcados com `docker`, fora da suíte
  padrão.
- Peças pequenas do `tempest-fastapi-sdk` 1.9.0 (#22), com os mesmos nomes:
  - `tempest_common.security`: o vocabulário `typ`/`amr`/`act`
    (`token_type_allowed`, `token_amr`, `token_actor`, `ACCESS_TOKEN_TYPE`,
    `MFA_AMR`...); `token_deadline` e `unverified_jwt_expiry`, que leem o
    `exp` de um token já aceito; e a regra do `sub` VAPID
    (`check_vapid_subject`, `is_valid_vapid_subject`,
    `VAPID_SUBJECT_PATTERN`).
  - `tempest_common.http`: requisição condicional e intervalo de bytes da
    RFC 9110 (`is_not_modified`, `if_range_allows`, `etag_matches`,
    `resolve_byte_range`, `ByteRange`, `RangeNotSatisfiableError`,
    `format_http_date`, `parse_http_date`, `to_http_datetime`), que no SDK
    eram um módulo privado.
- `IdTokenSigner` em `tempest_common.security` (issue #1215 do SDK): token
  compacto, determinístico e sem estado sobre um UUID,
  `v<versão>.<id hex>.<HMAC-SHA256 em base64url>`, com a chave derivada por
  contexto. `verify` devolve o id ou `None`, em tempo constante, e recusa
  outro contexto, outra versão, assinatura alterada ou truncada e qualquer
  outra grafia do mesmo token. Página nova Ids assinados.
- `DeferredJWTUtils` em `tempest_common.security` (parte da issue #1230 do
  SDK): um `JWTUtils` construído sem chave, que a recebe em `bind(secret)`
  no boot, do banco ou de um cofre. Antes do `bind`, `encode` e `decode`
  levantam `RuntimeError` e `decode_or_none` devolve `None`; chave vazia é
  recusada.
- `tempest_common.security.oauth` (#20): `GoogleOAuthClient`,
  `GitHubOAuthClient`, `OIDCProvider`, `OIDCTokenVerifier` e os tipos em
  volta (`OAuthUser`, `OAuthTokens`, `OAuthClient`, `OAuthAudienceVerifier`,
  `generate_oauth_state`), copiados do `tempest-fastapi-sdk` 1.9.0 com os
  mesmos nomes e assinaturas. Os erros são `OAuthError`,
  `OAuthProviderUnavailableError`, `OAuthTokenRejectedError`,
  `OAuthTokenAudienceMismatchError` e `OAuthAudienceUnverifiableError`, com
  o status, o `code` e a mensagem das exceções do SDK, e saem por
  `make_error`. Extra novo `[oauth]` (PyJWT e `cryptography`), só para o
  `OIDCTokenVerifier`. Página nova OAuth e OIDC.
- `tempest_common.webpush` (#29): `WebPushDispatcher`, os schemas da
  inscrição e da notificação e os erros `WebPushError`, `WebPushGoneError`,
  `WebPushEndpointRefusedError` e `WebPushConfigurationError`, copiados do
  `tempest-fastapi-sdk` 1.9.0 com os mesmos nomes e assinaturas. Extra novo
  `[webpush]` (`pywebpush` e `cryptography`), importado no primeiro envio.
  O router, o serviço com banco e o FCM ficam no SDK. Página nova Web Push.
- Datas no fuso local em `tempest_common.utils` (#17, e
  tempest-fastapi-sdk#1201): `to_local`, `local_date`, `local_day_start` e
  `local_day_end` (limites do dia em UTC, fim exclusivo, certos em dia de 23h e
  de 25h), `month_key`, `iso_week_key`, `format_local_date`,
  `format_local_time`, `format_local_datetime` e `timezone_for_uf` (fuso da
  capital da UF). O fuso é obrigatório e aceita `ZoneInfo | str`; nome que não
  existe levanta `ValidationValueError` com o código `INVALID_TIMEZONE`,
  traduzido no catálogo. `month_key`, `iso_week_key` e os limites do dia
  recusam um `datetime` com `TypeError`. Página nova: Datas e fusos.
- `OptionalTextField` (texto em branco vira `None`) e `CollapsedStrField`
  (espaços repetidos viram um) em `tempest_common.fields`, com as funções
  `blank_text_as_none` e `collapse_whitespace` (#18). `min_length` e
  `max_length` declarados em `= Field(...)` medem o texto já normalizado.
- Subpacote `tempest_common.streak` (tempest-fastapi-sdk#1195): sequência de
  dias com perdão mensal em funções puras. `StreakState` (schema congelado),
  `advance_streak`, `replay_streak`, `effective_streak`,
  `forgive_missed_days` e `calendar_days_between`. O perdão é um contador por
  `month_key`, cobrado do mês do dia que faltou, e a página traz a conversão
  de outros formatos.
- `strict_types`, `typed` e `require_annotations` em `tempest_common.utils`, e
  `to_snake_case` em `tempest_common.text`, vindos do `tempest-fastapi-sdk`
  (`core/typed.py` e `utils/naming.py`) com os mesmos nomes e o mesmo
  comportamento (#22). Página nova: Tipagem em runtime.
- `redact_request_url`, `CREDENTIAL_QUERY_KEYS`, `CREDENTIAL_QUERY_PATTERN`,
  `credential_query_keys`, `credential_query_pattern` e
  `register_credential_query_keys` em `tempest_common.redaction`, vindos do
  `tempest-fastapi-sdk` (`core/url_redaction.py`, com as chaves e o registro da
  tempest-fastapi-sdk#1244).
- `init_sentry`, `SentryComponentEnum`, `SENTRY_COMPONENT_TAG` e
  `SENTRY_INSTALL_HINT` em `tempest_common.redaction`, vindos do
  `tempest-fastapi-sdk` (`core/sentry_init.py`), com o extra `[sentry]`
  (`sentry-sdk>=2.56.0`). As settings entram pelo protocolo
  `SentrySettingsLike`, e a mensagem do `ImportError` cita
  `tempest-common[sentry]` (#22).
- `describe_exception` e `safe_exc_info` em `tempest_common.redaction`
  (tempest-fastapi-sdk#1207): a mensagem e o traceback de uma exceção sem o
  valor que a causou, também em `__cause__`, `__context__` e `ExceptionGroup`.
  O `ValidationError` do Pydantic já vem registrado;
  `register_exception_describer` declara outros tipos. `RedactedError`,
  `ExceptionRedactor` e `dotted_type_name` vêm do SDK, e
  `describe_validation_errors` resume qualquer lista de `errors()`.
- `spawn_background` (tempest-fastapi-sdk#1227) e `run_periodically`
  (tempest-fastapi-sdk#1229) em `tempest_common.lifecycle`. O primeiro guarda
  a referência da task e loga a exceção com o rótulo; o segundo repete um
  trabalho enquanto o contexto está aberto, sem sobrepor rodadas, segue depois
  de uma que falhou e, ao sair, cancela e espera. Página nova: Tarefas em
  segundo plano.
- Subpacote `tempest_common.status` (tempest-fastapi-sdk#1250):
  `StatusTransitions` confere uma mudança de status contra uma tabela tirada
  de um enum (`ensure`, `allows`, `allowed_from`, `is_terminal`) e levanta a
  exceção do domínio, ou `InvalidStatusTransitionError` (`409`,
  `INVALID_STATUS_TRANSITION`). Página nova: Transições de status.
- `tempest_common.email` (extra novo `[email]`: `aiosmtplib>=5.1.2`,
  `jinja2>=3.1.6`), copiado do `tempest-fastapi-sdk` 1.9.0: `EmailUtils`
  (`send`, `send_many`, `render_template`, `require_enabled`),
  `EmailAttachment`, `BulkEmailReport`, `FailedRecipient`,
  `DEFAULT_BULK_BATCH_SIZE` e `DEFAULT_BULK_CONCURRENCY`. Falha de transporte
  é `EmailDeliveryError` (503 `EMAIL_UNAVAILABLE`), e mailer desligado é
  `IntegrationDisabledError`, os dois por `make_error`. Importar o módulo não
  carrega `aiosmtplib` nem Jinja2. Os templates que o SDK embutia entram por
  `register_bundled_templates(pasta, default_locale=...)`, consultado depois
  do `template_dir` do projeto (#21).
- `tempest_common.testing` com `FakeEmailUtils` e `SentEmail`, do
  `tempest_fastapi_sdk.testing.fakes` (#21).
- `tempest_common.images.strip_image_metadata` (extra `[image]`), do
  `tempest_fastapi_sdk.utils.images`, com `ImageDecodeError` (422),
  `ImageTypeMismatchError` e `ImageFormatUnsupportedError` (415, também
  `InvalidFileTypeError`) e `ImageTooLargeError` (413, também
  `PayloadTooLargeError`) (#21).
- `tempest_common.media.InvalidFileTypeError` (415 `INVALID_FILE_TYPE`).
- `UploadStorage`, `LocalUploadStorage`, `S3UploadStorage`, `UploadResult`,
  `SupportsWebViewLink` e `ContentValidator` em `tempest_common.storage`, do
  `tempest_fastapi_sdk.utils.storage_backends`. O `LocalUploadStorage` grava
  por `asyncio.to_thread` e não precisa mais do `aiofiles` (#21).
- `tempest_common.storage.ObjectStorageClient`, o protocolo único que
  `LocalObjectStorageClient`, `AsyncS3Client` e `BucketRoutedS3Client`
  cumprem, e `ReadableObjectStore`, a parte dele que só lê. Para isso o
  client local ganha `ensure_bucket` e `bucket_exists`, e o S3 ganha
  `write_stream`, que passa o corpo por um arquivo temporário e só envia
  depois do último bloco (mauriciobenjamin700/tempest-fastapi-sdk#1245).
- `ObjectUploadStorage`, um `UploadStorage` sobre qualquer
  `ObjectStorageClient` (ou uma função que o devolve), com bucket, content
  type, metadados e link assinado
  (mauriciobenjamin700/tempest-fastapi-sdk#1231).
- `StoredPathLayout`, `StoredPathKind` e `check_object_key`: o caminho que o
  banco guarda vira bucket, chave, URL pública ou link assinado, e
  `find_missing` acha os caminhos sem objeto com uma listagem por bucket
  (mauriciobenjamin700/tempest-fastapi-sdk#1213).
- `copy_storage`, `StorageCopyReport` e `DirectoryObjectSource`: copia um
  bucket (ou uma pasta comum) para outro storage, confere cada objeto por
  SHA-256 e, rodado de novo, pula o que já está lá com o mesmo tamanho
  (mauriciobenjamin700/tempest-fastapi-sdk#1247).

### Alterado

- Todo método de nível do `LogUtils`, com `error_500` e `exception`, aceita
  uma exceção em `exc_info`.
- `tzdata>=2025.2` entra na base, sem teto. O `zoneinfo` usa a base de fusos
  do sistema e, sem ela, este pacote. Teste em
  `tests/utils/test_local_time.py`.

### Corrigido

- Chave PIX que era um CNPJ alfanumérico com três letras podia ser lida como
  CPF: as letras eram descartadas, e os 11 dígitos restantes às vezes formam
  um CPF válido de outra pessoa (`66ABC950584660` virava `66950584660`).
- `format_document` descartava as letras do documento: `12ABC345000188`, um
  CNPJ alfanumérico, saía `123.450.001-88`, com cara de CPF. Agora sai
  `12.ABC.345/0001-88`, e um valor com letras que não é CNPJ válido volta como
  entrou.
- `is_valid_cnpj` recusa dígito fora do ASCII. Antes aceitava algarismo
  arábico-índico e `normalize_cnpj` o devolvia sem converter.
- `resolve_byte_range` e `parse_http_date` ignoram um header que o `int` ou o
  `datetime` não leem: `Range: bytes=` com mais de 4300 dígitos levantava
  `ValueError`, e `If-Modified-Since`/`If-Range` com ano ou fuso fora de
  faixa, `OverflowError`. No `tempest-fastapi-sdk` até a 1.9.0, que tem o
  mesmo código, o cliente derruba a rota de arquivo com um `500`; a correção
  chega lá quando ele passar a usar estas funções.
- Os clientes OAuth levantam `OAuthError` (`502`) quando o provedor responde
  `2xx` sem o que foi pedido: a troca do `code` sem `access_token` (por
  exemplo `{"error": "bad_verification_code"}`) ou um corpo que não é um
  objeto JSON. No SDK até a 1.9.0 era `KeyError`, `TypeError` ou
  `JSONDecodeError`.

### Segurança

- `mask_url_password` procurava o esquema da URL a partir de cada letra do texto: 20 mil letras sem `://` levavam 0,55 s, e o custo cresce com o quadrado do tamanho. Agora acha o `://` e lê a autoridade uma vez. Uma segunda URL colada na primeira (`http://a,http://user:senha@host`) também passa a ser mascarada. Teste: `tests/utils/test_url.py`.
- `EMAIL_PATTERN` não devolve mais o que leu: um `fullmatch` sobre endereços colados que falha termina logo. Teste: `tests/redaction/test_redaction_cost.py`.
- `GoogleOAuthClient.verify_token_audience` manda o token no corpo de um
  `POST`, não mais na URL de um `GET`: o `httpx` registra toda URL em `INFO`,
  e o token de quem fazia login ia para o log do serviço. O
  `OIDCProvider(tokeninfo_url=...)` continua com `GET ?access_token=`, o
  único formato que um tokeninfo genérico garante.
- O `repr` de `OAuthTokens` não mostra mais `access_token`, `refresh_token`,
  `id_token` nem `raw`.
- Um perfil com o id nulo (`{"sub": null}`) é recusado com `OAuthError`. No
  SDK até a 1.9.0 ele virava o usuário de id `"None"` no cliente do Google e
  no do GitHub, a mesma conta para toda resposta assim.
- Web Push: o `repr` da inscrição não mostra mais o `endpoint` nem o `auth`,
  e a mensagem e o log do `WebPushDispatcher` deixam de trazer o
  `usuário:senha@` de um endpoint.
- **`is_public_address` recusa todo IPv6 fora de `2000::/3`**, o único bloco
  de onde saem endereços públicos. Até a 0.6.0 passavam a forma traduzida de
  um IPv4 (`::ffff:0:127.0.0.1`) e o espaço que ninguém recebeu (`4000::1`),
  porque o `ipaddress` responde que são globais. O 6to4 (`2002::/16`) também é
  recusado em toda versão do Python. Só importa em rede com tradutor ou túnel
  IPv6. `::ffff:x.x.x.x` e NAT64 (`64:ff9b::/96`) continuam julgados pelo IPv4
  que carregam. Teste: `tests/http/test_egress.py`.
- `make_sentry_before_send` esconde o valor que uma validação recusou. O texto
  de um `ValidationError` imprime `input_value=...`, e o Sentry o manda uma vez
  por exceção da cadeia e de novo nas variáveis de cada frame. O callback lê a
  exceção no `hint` e escreve o resumo do `describe_exception`, também quando o
  Sentry cortou o texto. Num erro que chega só como texto
  (`logger.error(f"recusado: {error}")`), o `input_value` some. Testes com o
  `sentry-sdk` real: `tests/redaction/test_sentry_refused_values.py`.
- `describe_exception` e `safe_exc_info` reconhecem o erro citado por `repr`
  (`f"{error!r}"`, um `KeyError`, uma lista de erros), que troca a quebra de
  linha por `\n` e não casava com o texto original.
- O `EMAIL_PATTERN` lê o texto em tempo linear. O custo crescia com o quadrado
  do tamanho: uma sequência de 100 000 letras numa linha de log levava 4,6 s, e
  agora fica abaixo do 1 s que `tests/redaction/test_redaction_cost.py` cobra.
  Endereços colados (`a@b.co1@c.com`) viram um `[REDACTED]` só.

## [0.6.0] — 2026-12-22

### Segurança

- `make_sentry_before_send` (e `RedactionPolicy.redact_in_place` /
  `redact_value`) passa a ler toda lista ou tupla de dois itens cujo
  primeiro item é um nome sensível (`str`, `bytes` ou a renderização
  `b'...'` do `sentry-sdk`) como par `(nome, valor)` e troca o valor
  inteiro, mantendo o tipo. Antes, os headers `Cookie` (com
  `tempest_session` e `tempest_admin`) e `X-Token` do `scope` ASGI nos vars
  do frame chegavam ao Sentry em claro; só o `Authorization` era filtrado,
  pelo formato `Bearer`. A política padrão do Sentry soma o fragmento
  `session` às chaves. Muda a saída: o `Authorization` do `scope` passa de
  `b'Bearer [Filtered]'` para `b'[Filtered]'`, e uma variável ou chave
  com `session` no nome vira `[Filtered]` no Sentry. Para manter o
  comportamento antigo de chaves, passe a sua `RedactionPolicy` a
  `make_sentry_before_send(policy)`.
- `InMemoryThrottleBackend` guarda os prazos num heap e o `incr` tira só as
  chaves vencidas, em vez de varrer o dicionário inteiro a cada escrita.
  Medido no `AttemptThrottle.hit` de uma chave fixa: com 32 000 chaves
  vivas, a mediana caiu de ~650 µs para ~1 µs, e não cresce mais com o
  número de chaves que uma rota anônima deixa criar.
- `VoucherDocument.height` ganha o `pattern` de `Branding.margin`
  (`^[A-Za-z0-9 .%]{1,40}$`). O valor é escrito dentro de `<style>`, e um
  `height` com `}` fechava a regra e acrescentava `url(...)`, que o
  renderizador buscava com `AssetPolicy(allow_remote=True)`. **Quebra:**
  `height` com outro formato (`calc(...)`, por exemplo) agora falha na
  validação. **Migração:** passe um comprimento simples (`99mm`, `4in`,
  `50%`). Um teste novo exige `pattern` em todo campo que um template
  embutido escreve em CSS.
- `AssetPolicy.max_bytes` passa a valer para assets `http(s)://` (antes só
  para `file://`): o corpo é lido até um byte além do teto e recusado com
  `AssetRefused`.
- `LocalObjectStorageClient.encrypt_existing()` só pula um objeto quando o
  cabeçalho é válido **e** o primeiro bloco autentica com uma chave do
  anel. Antes bastava começar com `TFSDKENC`: um upload com cabeçalho
  forjado ficava em plaintext, e um com versão inválida abortava a
  migração e deixava em plaintext toda chave listada depois dele.
  Cabeçalho que não é do formato vira plaintext e é cifrado; cabeçalho bem
  formado que não verifica é reportado. `encrypt_existing()` e
  `reencrypt()` processam todos os objetos e só então levantam
  `StorageIntegrityError`, cujo novo atributo `failed_keys` nomeia as
  chaves que falharam (fora de `details`).

## [0.5.0] — 2026-12-20

### Adicionado

- Grupo K da onda 0.5.0 (issue #1104 do SDK): `AsyncResourceLifecycle` em
  `tempest_common.lifecycle` (B4, o contrato assíncrono sem framework de
  `is_connected`, `connect`, `disconnect`, `lifespan` e `async with`,
  rastreando entradas por instância e por `asyncio.Task`, deixando no SDK
  apenas o adaptador `Depends(..., scope="lifespan")`); `mask_url_password`
  em `tempest_common.utils` (versão pura por regex de `utils/_url.py`, sem
  `sqlalchemy.engine.make_url`); e `tempest_common.cache` (`AsyncRedisManager`,
  `CacheInvalidator`, `cached`, `namespace_registry_key` e
  `tag_registry_key`), copiado do `tempest-fastapi-sdk` 1.3.5 com os
  mesmos nomes públicos e o extra novo `[redis]` (`redis>=8.1.0`, mesmo
  piso do `[cache]` do SDK). `AsyncRedisManager` herda
  `AsyncResourceLifecycle` e acrescenta `is_connected`; sem o extra,
  `connect()` levanta `ImportError` citando `tempest-common[redis]` e
  `tempest-fastapi-sdk[cache]`. Página bilíngue Cache e seções novas em
  Ciclo de vida, Utilitários e Instalação.
- Grupo L da onda 0.5.0 (issue #1104 do SDK), copiado do
  `tempest-fastapi-sdk` 1.3.5 com os mesmos nomes públicos, em
  `tempest_common.storage` e `tempest_common.storage.tus`: `AsyncS3Client`,
  `BucketRoutedS3Client`, `ObjectStat`, `PutObjectItem`,
  `ObjectDeleteError`, `PresignedPost`, `POST_FILE_FIELD`,
  `DownloadableStore`, `LocalObjectStorageClient`,
  `LocalObjectNotFoundError`, `LocalObjectCipher`,
  `DEFAULT_LOCAL_STORAGE_ROUTE_PREFIX`, `DEFAULT_LOCAL_MAX_UPLOAD_BYTES`,
  constantes `LOCAL_*`, `bound_purpose`, `TusUpload`, `TusStore`,
  `LocalTusStore`, `S3TusStore`, `TusObjectClient` e os codecs de
  metadados tus. Novo protocolo `BucketCredentialLike` no lugar de
  `StorageBucketCredential`. Extras novos `[s3]` (`minio>=7.2.20`) e
  `[storage-encryption]` (`cryptography>=50.0.1`), ambos importados de forma
  lazy. Erros sem framework em `tempest_common.storage.errors`, sempre
  construídos por `make_error`: `StorageError` (502 `STORAGE_ERROR`),
  `StorageUnavailableError` (503 `STORAGE_UNAVAILABLE`),
  `StorageObjectNotFoundError` (404 `STORAGE_OBJECT_NOT_FOUND`, também
  `NotFoundError` e `FileNotFoundError`), `StorageIntegrityError` (500
  `STORAGE_INTEGRITY_ERROR`), `IntegrationDisabledError` (503
  `INTEGRATION_DISABLED`) e `TusInvalidHeaderError` (400
  `TUS_HEADER_INVALID`); `write_stream` reutiliza `PayloadTooLargeError`.
  Os `__init__` de `storage` e `storage.tus` usam `load_lazy_attribute`.
  As respostas e rotas HTTP (`download_response`, `accel_redirect_response`,
  `serve_object`, `object_download_response`, `verify_link`,
  `signature_dependency`, `make_local_storage_router` e `make_tus_router`)
  ficam no SDK. Página bilíngue Storage.
- Grupo M da onda 0.5.0 (issue #1104 do SDK), copiado do
  `tempest-fastapi-sdk` 1.3.5 com os mesmos nomes públicos e `__init__`
  lazy (`load_lazy_attribute`):
  - `tempest_common.pdf`: `assets`, `documents`, `formatting`, `pages`,
    `qr`, `reader`, `renderer` e os templates embutidos (5 documentos, mais
    base, partes e CSS). O `router.py`
    (FastAPI) fica no SDK. Novos extras `[pdf]` (`weasyprint>=69.0`,
    `jinja2>=3.1.6`, `segno>=1.6.6`), `[pdf-read]` (`pypdf>=6.21.4`) e
    `[pdf-layout]` (`pdfplumber>=0.11.7`). Exceções sem framework em
    `tempest_common.pdf.errors`, levantadas sempre por `make_error`:
    `AssetRefused` (422 `PDF_ASSET_REFUSED`), `TemplateNotFound` (404
    `PDF_TEMPLATE_NOT_FOUND`), `PdfDecryptError` (400
    `PDF_DECRYPT_FAILED`) e `PdfExtractError` (422 `PDF_EXTRACT_FAILED`).
  - `tempest_common.spreadsheet`: `_rows`, `formats`, `google`, `reader`,
    `styles` e `writer`, reutilizando `XLSX_MEDIA_TYPE` de
    `tempest_common.media`. Novo extra `[spreadsheet]` (`openpyxl>=3.1.5`);
    o caminho CSV do Google Sheets fica na base. Exceções sem framework em
    `tempest_common.spreadsheet.errors`, levantadas sempre por
    `make_error`: `InvalidSpreadsheetError` (422 `SPREADSHEET_INVALID`),
    `SheetNotFoundError` (422 `SPREADSHEET_SHEET_NOT_FOUND`),
    `SpreadsheetRowError` (422 `SPREADSHEET_ROW_INVALID`),
    `SpreadsheetTooLargeError` (413 `SPREADSHEET_TOO_LARGE`),
    `GoogleSheetAccessError` (502 `GOOGLE_SHEET_UNAVAILABLE`) e
    `GoogleSheetRowError` (422 `GOOGLE_SHEET_ROW_INVALID`, subclasse de
    `SpreadsheetRowError`).
  - Guard `tests/test_spreadsheet_event_loop_guard.py` portado do SDK,
    provando que os leitores assíncronos executam fora do event loop.
  - Páginas bilíngues PDF e Planilhas, com entradas na referência, no
    índice, na instalação e no README.

## [0.4.1] — 2026-12-19

### Corrigido

- O `AttemptThrottle` (`reserve` e `raise_if_blocked`) volta a chamar a
  classe passada em `exception=` como o `tempest-fastapi-sdk` 1.3.3 chamava,
  `exception(message=message, retry_after_seconds=n)`. A 0.4.0 a construía por
  `make_error`, que passa `code=` e `details=`, e uma subclasse de consumidor
  cujo `__init__` aceita só `(message=None, *, retry_after_seconds=None)`
  levantava `TypeError` no lugar do `429`
  (`tests/security/test_throttle.py`). Com o padrão (`TooManyRequestsError`)
  a recusa continua saindo de `make_error`, e a classe registrada por uma
  camada web é a que sobe. `TooManyRequestsError` passa a aceitar
  `retry_after_seconds` (keyword-only), guardado em
  `details["retry_after_seconds"]` e no atributo novo `retry_after_seconds`,
  e aceita `message` também por keyword.

## [0.4.0] — 2026-12-19

### Adicionado

- Grupo G da onda 0.4.0 (issue #1104 do SDK), copiado do
  `tempest-fastapi-sdk` 1.3.3 com os mesmos nomes públicos, em
  `tempest_common.security`: `PasswordUtils`, `PasswordPolicy`,
  `PasswordPolicyViolation`, `PasswordSettingsLike`,
  `PasswordViolationCodeEnum`, `check_password_policy`, `generate_password`
  e `DEFAULT_GENERATED_PASSWORD_LENGTH` (de `utils/password.py`, bcrypt no
  novo extra `[password]`); `JWTUtils` (de `utils/jwt.py`, PyJWT no novo
  extra `[jwt]`); `sign_path`, `verify_path`, `SIGNED_URL_EXPIRES_PARAM` e
  `SIGNED_URL_SIGNATURE_PARAM` (de `utils/signed_url.py`, mesmo rótulo de
  derivação, então a URL assinada por um pacote confere no outro);
  `AttemptThrottle`, `InMemoryThrottleBackend`, `ThrottleBackend`,
  `ThrottleStatus` e `login_throttle_key` (de `utils/throttle.py`). As
  recusas são classes sem framework em `tempest_common.security.errors`,
  levantadas sempre por `make_error`: `PasswordTooLongError` (422
  `VALIDATION_ERROR`, também `ValueError`), `InvalidTokenError` (401
  `INVALID_TOKEN`), `ExpiredTokenError` (401 `TOKEN_EXPIRED`),
  `InvalidSignedURLError` (403 `SIGNED_URL_INVALID`) e
  `ExpiredSignedURLError` (403 `SIGNED_URL_EXPIRED`); o throttle levanta
  `TooManyRequestsError` com `retry_after_seconds` em `details`. Páginas
  bilíngues Senhas, JWT, URLs assinadas e Limite de tentativas.
- Grupo I da onda 0.4.0 (issue #1104 do SDK), copiado do
  `tempest-fastapi-sdk` 1.3.3 com os mesmos nomes públicos:
  `tempest_common.authz` com `PermissionRegistry`, `permission`,
  `has_perm`, `check_permission`, `default_registry`, `PermissionMixin`
  (de `authz/permissions.py`) e `requires`, `Guard`, `USER_PARAM_NAMES`,
  `declared_guards`, `guard_metadata`, `guarded_user_param`,
  `TempestPermissionError`, `GuardContractWarning` (de
  `authz/requires.py`); e `tempest_common.flags` com `FeatureFlags` e os
  backends de memória, ambiente, Redis e composto (de `flags/backends.py`
  e `flags/service.py`). A recusa de `check_permission` sai de
  `make_error(ForbiddenError, ...)`. Novos no `@requires`:
  `register_user_type` (no lugar do `BaseModel` do SQLAlchemy que o SDK
  importava) e `register_denial_type` (no lugar do `AppException`), e um
  guard que devolve `bool` avisa mesmo sem tipo de usuário registrado.
  Sem extra novo: o backend Redis recebe o cliente. Páginas bilíngues
  Autorização e Feature flags.
- Grupo H da onda 0.4.0 (issue #1104 do SDK), copiado do
  `tempest-fastapi-sdk` 1.3.3 com os mesmos nomes públicos: em
  `tempest_common.schemas`, `BasePaginationFilterSchema`,
  `BasePaginationSchema`, `CompactPaginationFilterSchema`,
  `CompactPaginationSchema`, `CursorPaginationFilterSchema`,
  `CursorPaginationSchema`, `SyncFilterSchema`, `SyncPaginationSchema`,
  `encode_cursor`, `decode_cursor`, `DEFAULT_MAX_PAGE_SIZE` e
  `DEFAULT_MAX_CURSOR_LIMIT` (de `schemas/pagination.py`), e
  `BaseSearchSchema` e `DEFAULT_MAX_SEARCH_TERM` (de `schemas/search.py`).
  Novo `OrderByNotAllowedError(InvalidInputError)`
  (`code="ORDER_BY_NOT_ALLOWED"`, `field="order_by"`), a versão sem
  framework do `OrderByNotAllowedException`. O `order_by` fora de
  `orderable_columns` e a coluna fora de `searchable_columns` saem de
  `make_error` (`OrderByNotAllowedError` e `InvalidInputError`), então a
  classe registrada pela camada web é a que sobe. Página bilíngue Paginação
  e busca.
- Grupo J da onda 0.4.0 (issue #1104 do SDK): `tempest_common.eventsourcing`,
  copiado de `eventsourcing/events.py`, `store.py` e `aggregate.py` do
  `tempest-fastapi-sdk` 1.3.3 com os mesmos nomes públicos (`DomainEvent`,
  `EventRegistry`, `EventMetadata`, `RecordedEvent`, `AppendResult`,
  `Snapshot`, `StreamStateEnum`, `UnknownEventTypeError`, `EventStore`,
  `Aggregate`, `AggregateRepository`). Novo `WrongExpectedVersionError`
  (`ConflictError`, `code` `EVENTSOURCING_WRONG_EXPECTED_VERSION`, o do
  `WrongExpectedVersionException` do SDK) e `wrong_expected_version_error`,
  que o constrói por `make_error` com a mesma mensagem e os mesmos
  `details` do SDK. Os backends SQL e KurrentDB, as tabelas e o
  `ProjectionRunner` ficam no SDK. Página bilíngue Event sourcing.

## [0.3.0] — 2026-12-19

### Adicionado

- Grupo F da onda 0.3.0 (issue #1104 do SDK), copiado do
  `tempest-fastapi-sdk` 1.3.1 com os mesmos nomes públicos:
  `tempest_common.media` com `sniff_mime`, `SNIFFABLE_MIMETYPES`,
  `HEIC_BRANDS`, `HEIF_STRUCTURAL_BRANDS` (o trecho sem framework de
  `utils/upload.py`), `guess_media_type`, `ImageMediaTypeEnum`,
  `XLSX_MEDIA_TYPE`, `DOCX_MEDIA_TYPE`, `PPTX_MEDIA_TYPE` (de
  `utils/media_types.py`); `tempest_common.fields` com os tipos de
  `utils/fields.py` (`CentsField`, `PercentField`, `SlugField`,
  `RawTextField`, `LocaleField`, `AllowedImageMediaTypes`,
  `image_media_type_field`...); e em `tempest_common.schemas`,
  `BaseResponseSchema`, `PrimaryKeySchemaMixin`, `ActiveFlagSchemaMixin`,
  `TimestampSchemaMixin` (de `schemas/response.py`), `ErrorResponseSchema`
  (de `schemas/errors.py`) e `build_pagination_link_header` (de
  `schemas/link_headers.py`). `typing-extensions` vira dependência
  declarada (o `TypeVar(default=...)` de `schemas/response.py`). Páginas
  bilíngues Campos e Tipos de mídia, e a seção de envelopes em Schemas.
- Grupo E da onda 0.3.0 (issue #1104 do SDK): família de erros sem
  framework em `tempest_common.errors`. `TempestError` (com `message`,
  `code`, `status_code` e `details`) e as categorias `InvalidInputError`
  (422), `UnauthorizedError` (401), `ForbiddenError` (403), `NotFoundError`
  (404), `ConflictError` (409), `PayloadTooLargeError` (413) e
  `TooManyRequestsError` (429), com os `code` das exceções do SDK.
  `ErrorKindEnum`, `ErrorFactory`, `register_error_factory`, `make_error` e
  `DEFAULT_ERRORS` promovidos do `tempest-agents` com a mesma assinatura
  (o enum ganha `UNAUTHORIZED`, `CONFLICT` e `TOO_MANY_REQUESTS`; `make_error`
  aceita `message=None`). Novo `register_error_class`: a camada web registra
  uma subclasse da classe sem framework (`class X(ValidationException,
  PasswordTooLongError)`) e `make_error(PasswordTooLongError, ...)` passa a
  devolvê-la, com o `code` da classe daqui. Os dois registros são um só por
  processo.
- `tempest_common.i18n` (grupo E), copiado de `exceptions/i18n.py` do SDK
  1.3.1 com os mesmos nomes: `MessageCatalog`, `parse_accept_language`,
  `DEFAULT_LOCALE`, `VALIDATION_KEY_PREFIX` e `default_message_catalog`, que
  traz só os códigos das categorias de `tempest_common.errors`, a tabela
  PT-BR de todo tipo de erro do pydantic e os códigos dos validadores BR. A
  tabela do pydantic cobre a união do piso (2.13.5) e do lock (2.14.4):
  ganhou os nove tipos novos da 2.14 e mantém o `string_sub_type`, que a
  2.14 removeu. Páginas bilíngues Mensagens (i18n) e Erros reescrita.

## [0.2.0] — 2026-12-19

### Adicionado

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
- `tempest_common.redaction` e `tempest_common.logging` (grupo B da onda
  0.2.0, issue #1104 do SDK), copiados do `tempest-fastapi-sdk` 1.3.1 com os
  mesmos nomes: `RedactionPolicy`, `RedactionFilter`,
  `redact_capability_url` e os padrões `DEFAULT_REDACT_*`/`*_PATTERN` (de
  `core/redaction.py`); `make_sentry_before_send`, `SentryBeforeSend`,
  `SENTRY_FILTERED`, `SENTRY_META_KEY` (de `core/sentry.py`);
  `configure_logging`, `configure_root_once`, `reinitialize_logging`,
  `JSONFormatter`, `validate_rotate_when` e as constantes de arquivo/rotação
  (de `core/logging.py`); `LogUtils` (de `utils/log.py`). A trava
  `_root_configured` de `configure_root_once` mora em
  `tempest_common.logging.config`. Sem extra novo: o `sentry-sdk` e o
  `opentelemetry-sdk` entram só no grupo `dev`, para os testes.
- `tempest_common.br`: validadores, normalizadores e tipos Pydantic de CPF,
  CNPJ, CEP, telefone e chave PIX (`br/regex.py`, de `utils/regex.py` do SDK)
  e os 27 estados, regiões e municípios (`br/locations.py`, de
  `utils/locations.py`), com o `br_locations.json` dentro da wheel.
  `tempest_common.errors`: `ValidationValueError` (de
  `exceptions/value_errors.py`), que os validadores BR levantam. Mesmos
  nomes do SDK, para o SDK 1.3.2 reexportar os mesmos objetos.
- `tempest_common.mypy`: o plugin do mypy que lê o campo enum de um model com
  `use_enum_values` como o valor (`EnumValuesPlugin`, `plugin`,
  `METADATA_KEY`, de `tempest_fastapi_sdk/mypy.py`), e
  `tempest_common.lazy`: `load_lazy_attribute`, o `__getattr__` da PEP 562
  para `__init__` lazy (de `tempest_fastapi_sdk/_lazy.py`). O próprio
  `tempest-common` passa a rodar o mypy com o plugin.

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
