# tempest-common — developer & release automation.
#
# Run `make` (or `make help`) to see every target. Mirrors the
# tempest-fastapi-sdk Makefile, trimmed to what this package needs: there is
# no CI (nothing here depends on GitHub Actions), so `make release` is the
# only place the suite runs before a tag.

PACKAGE := tempest_common
PYTHON_VERSION := 3.12

.DEFAULT_GOAL := help
.PHONY: help install lint fix fmt fmt-check type test test-docker check build smoke audit version release publish docs-build docs-serve docs-deploy clean

help: ## List available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

## ---------- setup ----------

install: ## Sync dependencies with every extra and the docs group
	uv sync --all-extras --group docs

## ---------- code quality ----------

lint: ## Run ruff lint
	uv run ruff check .

fix: ## Apply every ruff autofix + format
	uv run ruff check --fix .
	uv run ruff format .

fmt: ## Auto-format with ruff
	uv run ruff format .

fmt-check: ## Verify formatting without modifying files
	uv run ruff format --check .

type: ## Run mypy in strict mode
	uv run mypy $(PACKAGE)

# `-n auto` comes from [tool.pytest.ini_options].
test: ## Run pytest in parallel
	uv run pytest -p no:cacheprovider

# One worker per file: the tests of a module share one container by its name,
# and workers racing for that name would skip the ones that lose.
test-docker: ## Run the tests that start a real container (needs a docker daemon)
	uv run pytest -p no:cacheprovider -m docker --dist loadfile

check: lint fmt-check type test ## Run every gate (lint + format check + mypy + tests)

## ---------- supply chain ----------

# Audits the committed resolution (`--locked`) with every extra, the same
# way tempest-fastapi-sdk does. `--strict` fails when a package cannot be
# audited, so a lookup failure never reads as "no advisories".
# Known advisories with no fixed release yet (keep the reason next to each ID).
#
# pillow 13.0.0 (newest on PyPI on 2026-12-22; no fixed version exists).
#   INT32_MIN divided by -1 in ImageMath's integer divide/modulo raises SIGFPE.
#   tempest_common never calls ImageMath (`grep -rn ImageMath tempest_common`
#   finds nothing), and the wheel pins nothing, so a consumer resolves whatever
#   pillow PyPI serves either way. Drop this ID as soon as a fixed pillow ships.
#   CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9)
AUDIT_IGNORE := CVE-2026-137940
PIP_AUDIT_VERSION := 2.10.1
AUDIT_ARGS ?=

audit: ## Fail on any known advisory in the locked resolution (all extras, pip-audit)
	@req=$$(mktemp) && \
		uv export --locked --quiet --all-extras --no-dev --no-hashes --no-emit-project \
			--format requirements-txt -o "$$req" && \
		uvx pip-audit@$(PIP_AUDIT_VERSION) -r "$$req" --disable-pip --no-deps --strict \
			--progress-spinner off $(foreach id,$(AUDIT_IGNORE),--ignore-vuln $(id)) $(AUDIT_ARGS); \
		status=$$?; rm -f "$$req"; exit $$status

## ---------- packaging ----------

build: ## Build sdist + wheel into dist/
	rm -rf dist
	uv build

smoke: build ## Install the built wheel in a clean venv (no extra, then [image], then [password,jwt], then [metrics,prometheus], then [oauth], then [webpush]), import every subpackage and read the bundled BR dataset
	@rm -rf /tmp/$(PACKAGE)-smoke
	uv venv --quiet --python $(PYTHON_VERSION) /tmp/$(PACKAGE)-smoke
	uv pip install --python /tmp/$(PACKAGE)-smoke/bin/python --quiet "$$(ls dist/*.whl)"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "import $(PACKAGE) as m; \
		from $(PACKAGE).schemas import BaseSchema; \
		from $(PACKAGE).enums import BaseStrEnum, LocaleEnum; \
		from $(PACKAGE).context import request_id_ctx, get_request_id; \
		from $(PACKAGE).http import HTTPClient, RetryPolicy, async_retry, form_encode, is_not_modified, pin_public_address, resolve_byte_range; \
		from $(PACKAGE).lifecycle import ModelLifecycle; \
		from $(PACKAGE).text import FuzzyIndex; \
		from $(PACKAGE).utils import utcnow, modify_dict, local_date, timezone_for_uf; \
		from $(PACKAGE).streak import StreakState, advance_streak; \
		from $(PACKAGE).status import StatusTransitions; \
		from $(PACKAGE).images import decode_image; \
		from $(PACKAGE).errors import ValidationValueError; \
		from $(PACKAGE).br import list_states, normalize_cpf, normalize_city; \
		from $(PACKAGE).lazy import load_lazy_attribute; \
		from $(PACKAGE).logging import configure_logging, JSONFormatter, LogUtils; \
		from $(PACKAGE).redaction import RedactionPolicy, make_sentry_before_send, init_sentry; \
		from $(PACKAGE).security import constant_time_equal, generate_opaque_token, TOTPHelper; \
		from $(PACKAGE).money import format_currency_br, split_net; \
		from $(PACKAGE).introspection import accepts_keyword; \
		from $(PACKAGE).media import sniff_mime, guess_media_type, ImageMediaTypeEnum; \
		from $(PACKAGE).fields import CentsField, RawTextField, image_media_type_field; \
		from $(PACKAGE).schemas import BaseResponseSchema, ErrorResponseSchema, build_pagination_link_header; \
		from $(PACKAGE).schemas import BasePaginationFilterSchema, CursorPaginationFilterSchema, BaseSearchSchema, OrderByNotAllowedError, decode_cursor, encode_cursor; \
		from $(PACKAGE).errors import ErrorKindEnum, NotFoundError, TempestError, make_error, register_error_class; \
		from $(PACKAGE).i18n import MessageCatalog, default_message_catalog, parse_accept_language; \
		from $(PACKAGE).security import RSAWebhookSignatureVerifier, WebhookSignatureVerifier; \
		from $(PACKAGE).security import IdTokenSigner, check_vapid_subject, token_type_allowed; \
		from $(PACKAGE).security import PasswordUtils, JWTUtils, PasswordTooLongError, InvalidSignedURLError, sign_path, verify_path, AttemptThrottle, InMemoryThrottleBackend, check_password_policy, generate_password; \
		from $(PACKAGE).authz import PermissionRegistry, requires, register_user_type, register_denial_type; \
		from $(PACKAGE).flags import FeatureFlags, MemoryFeatureFlagBackend, EnvFeatureFlagBackend; \
		import asyncio; \
		from $(PACKAGE).eventsourcing import Aggregate, AggregateRepository, DomainEvent, EventRegistry, EventStore, WrongExpectedVersionError, wrong_expected_version_error; \
		from $(PACKAGE).lifecycle import AsyncResourceLifecycle; \
		from $(PACKAGE).utils import mask_url_password; \
		from $(PACKAGE).cache import AsyncRedisManager, CacheInvalidator, cached, namespace_registry_key, tag_registry_key; \
		import importlib.util, sys; \
		assert 'mypy' not in sys.modules, 'mypy leaked into the base import'; \
		assert importlib.util.find_spec('pyotp') is None, 'pyotp leaked into the base install'; \
		assert format_currency_br(__import__('decimal').Decimal('1234.5')) == 'R$$ 1.234,50', 'currency broken'; \
		assert importlib.util.find_spec('PIL') is None, 'Pillow leaked into the base install'; \
		assert not {'fastapi', 'starlette', 'sqlalchemy', 'alembic'} & set(sys.modules), 'framework imported'; \
		assert FuzzyIndex([('Sao Paulo', 1)]).search('sao paolo')[0].value == 1, 'fuzzy broken'; \
		assert len(list_states()) == 27, 'br_locations.json missing from the wheel'; \
		assert normalize_city('SP', 'sao paulo') == 'São Paulo', 'city lookup broken'; \
		assert normalize_cpf('529.982.247-25') == '52998224725', 'cpf broken'; \
		assert sniff_mime(b'\\x89PNG\\r\\n\\x1a\\n' + bytes(24)) == 'image/png', 'sniff broken'; \
		assert guess_media_type('a.xlsx').endswith('spreadsheetml.sheet'), 'media table missing'; \
		assert type(make_error(ErrorKindEnum.NOT_FOUND)) is NotFoundError, 'error registry broken'; \
		assert default_message_catalog().resolve('NOT_FOUND', 'pt') == 'Recurso não encontrado', 'catalog broken'; \
		assert importlib.util.find_spec('bcrypt') is None, 'bcrypt leaked into the base install'; \
		assert importlib.util.find_spec('jwt') is None, 'PyJWT leaked into the base install'; \
		exec('try:\n PasswordUtils()\nexcept ImportError as e:\n assert \"tempest-common[password]\" in str(e), e\nelse:\n raise AssertionError(\"PasswordUtils without bcrypt\")'); \
		exec('try:\n JWTUtils(\"s\")\nexcept ImportError as e:\n assert \"tempest-common[jwt]\" in str(e), e\nelse:\n raise AssertionError(\"JWTUtils without PyJWT\")'); \
		assert form_encode({'items': [{'price': 'p'}], 'note': None}) == {'items[0][price]': 'p'}, 'form_encode broken'; \
		hook = WebhookSignatureVerifier('s', prefix='sha256='); \
		assert hook.verify(b'b', 'sha256=' + hook.expected(b'b')) and not hook.verify(b'c', hook.expected(b'b')), 'webhook hmac broken'; \
		exec('try:\n RSAWebhookSignatureVerifier(\"k\").verify(b\"b\", \"AA==\")\nexcept ImportError as e:\n assert \"tempest-common[storage-encryption]\" in str(e), e\nelse:\n raise AssertionError(\"RSA verify without cryptography\")'); \
		record = __import__('uuid').uuid4(); \
		assert IdTokenSigner('s', 'a').verify(IdTokenSigner('s', 'a').sign(record)) == record and IdTokenSigner('s', 'b').verify(IdTokenSigner('s', 'a').sign(record)) is None, 'id signer broken'; \
		assert not token_type_allowed({'typ': 'refresh'}, ['access']) and check_vapid_subject('mailto:a@b.co') is None, 'token pieces broken'; \
		assert resolve_byte_range('bytes=-5', 10).content_range() == 'bytes 5-9/10', 'byte range broken'; \
		assert check_password_policy(generate_password()) is None, 'password policy broken'; \
		url = sign_path('/f/a', secret='s', purpose='p', expires_in=__import__('datetime').timedelta(minutes=1)); \
		q = dict(kv.split('=') for kv in url.split('?')[1].split('&')); \
		assert verify_path('/f/a', expires=int(q['expires']), signature=q['signature'], secret='s', purpose='p') is None, 'signed url broken'; \
		import asyncio; \
		assert asyncio.run(AttemptThrottle(InMemoryThrottleBackend(), max_attempts=1, window_seconds=60).hit('k')).blocked, 'throttle broken'; \
		assert not {'fastapi', 'starlette', 'sqlalchemy', 'alembic'} & set(sys.modules), 'framework imported'; \
		assert asyncio.run(FeatureFlags(EnvFeatureFlagBackend(environ={'FEATURE_X': 'on'})).is_enabled('x')), 'flags broken'; \
		assert asyncio.run(PermissionRegistry().has_perm(type('U', (), {'permissions': {'a.b'}})(), 'a.b')) is True, 'authz broken'; \
		assert requires(lambda user: None)(lambda user: user)(7) == 7, 'requires broken'; \
		assert decode_cursor(encode_cursor({'id': 1})) == {'id': 1}, 'cursor broken'; \
		assert BasePaginationFilterSchema(page_size=100).page_size == 100 and CursorPaginationFilterSchema().limit == 20, 'pagination broken'; \
		assert BaseSearchSchema(q='x').fields == [], 'search broken'; \
		assert type(make_error(OrderByNotAllowedError)) is OrderByNotAllowedError, 'order_by error broken'; \
		assert type(wrong_expected_version_error('s', expected_version=0, actual_version=1)) is WrongExpectedVersionError, 'eventsourcing error broken'; \
		assert EventRegistry(DomainEvent).types == frozenset({'DomainEvent'}), 'event registry broken'; \
		assert importlib.util.find_spec('redis') is None, 'redis leaked into the base install'; \
		assert mask_url_password('redis://:s3cret@h:6379/0') == 'redis://:***@h:6379/0', 'mask_url_password broken'; \
		assert issubclass(AsyncRedisManager, AsyncResourceLifecycle), 'AsyncRedisManager base broken'; \
		assert 's3cret' not in repr(AsyncRedisManager('redis://:s3cret@h:6379/0').client_proxy), 'proxy repr leaked secret'; \
		exec('try:\n asyncio.run(AsyncRedisManager(\"redis://h:6379/0\").connect())\nexcept ImportError as e:\n assert \"tempest-common[redis]\" in str(e) and \"tempest-fastapi-sdk[cache]\" in str(e), e\nelse:\n raise AssertionError(\"AsyncRedisManager connected without redis\")'); \
		from $(PACKAGE).storage import AsyncS3Client, BucketRoutedS3Client, LocalObjectCipher, LocalObjectStorageClient, StorageError, TusInvalidHeaderError; \
		from $(PACKAGE).storage.tus import LocalTusStore, S3TusStore, TusUpload, parse_upload_metadata, encode_upload_metadata; \
		assert importlib.util.find_spec('minio') is None, 'minio leaked into the base install'; \
		assert importlib.util.find_spec('cryptography') is None, 'cryptography leaked into the base install'; \
		exec('try:\n AsyncS3Client(\"h:9000\", \"a\", \"s\")\nexcept ImportError as e:\n assert \"tempest-common[s3]\" in str(e), e\nelse:\n raise AssertionError(\"AsyncS3Client without minio\")'); \
		exec('try:\n LocalObjectCipher({\"k\": bytes(32)})\nexcept ImportError as e:\n assert \"tempest-common[storage-encryption]\" in str(e), e\nelse:\n raise AssertionError(\"LocalObjectCipher without cryptography\")'); \
		assert type(make_error(StorageError)) is StorageError, 'storage error broken'; \
		assert parse_upload_metadata(encode_upload_metadata({'filename': 'a.txt'})) == {'filename': 'a.txt'}, 'tus metadata broken'; \
		from $(PACKAGE).pdf import PdfRenderer, ReceiptDocument, Party, AssetRefused, TemplateNotFound, PdfDecryptError, PdfExtractError, format_cents, valor_por_extenso, bundled_document_names, document_schema; \
		from $(PACKAGE).spreadsheet import BR_CURRENCY_FORMAT, DEFAULT_SHEET_STYLE, SheetStyle, Formula, Column, InvalidSpreadsheetError, SheetNotFoundError, SpreadsheetRowError, SpreadsheetTooLargeError, GoogleSheetAccessError, GoogleSheetRowError, google_sheet_export_url, read_google_sheet; \
		assert importlib.util.find_spec('weasyprint') is None, 'weasyprint leaked into the base install'; \
		assert importlib.util.find_spec('jinja2') is None, 'jinja2 leaked into the base install'; \
		assert importlib.util.find_spec('pypdf') is None, 'pypdf leaked into the base install'; \
		assert importlib.util.find_spec('pdfplumber') is None, 'pdfplumber leaked into the base install'; \
		assert importlib.util.find_spec('openpyxl') is None, 'openpyxl leaked into the base install'; \
		assert format_cents(123456) == 'R$$ 1.234,56', 'pdf formatting broken'; \
		assert valor_por_extenso(100) == 'um real', 'pdf extenso broken'; \
		assert 'receipt' in bundled_document_names(), 'pdf bundled docs missing'; \
		assert type(make_error(AssetRefused)) is AssetRefused, 'pdf error broken'; \
		assert type(make_error(TemplateNotFound)) is TemplateNotFound, 'pdf template error broken'; \
		assert type(make_error(PdfDecryptError)) is PdfDecryptError, 'pdf decrypt error broken'; \
		assert type(make_error(PdfExtractError)) is PdfExtractError, 'pdf extract error broken'; \
		assert type(make_error(GoogleSheetAccessError)) is GoogleSheetAccessError and GoogleSheetAccessError.status_code == 502, 'google sheet error broken'; \
		assert type(make_error(SpreadsheetTooLargeError)) is SpreadsheetTooLargeError and SpreadsheetTooLargeError.status_code == 413, 'spreadsheet error broken'; \
		assert google_sheet_export_url('abc123') == 'https://docs.google.com/spreadsheets/d/abc123/export?format=csv', 'google sheet url broken'; \
		exec('try:\n from $(PACKAGE).pdf import extract_pdf_text\n extract_pdf_text(b\"\")\nexcept ImportError as e:\n assert \"tempest-common[pdf-read]\" in str(e), e\nelse:\n raise AssertionError(\"extract_pdf_text without pypdf\")'); \
		from $(PACKAGE).slides import SlideRenderer, parse_slides; \
		import asyncio; \
		deck = parse_slides('Lesson 1: A\nTitle here\nSome text here.'); \
		assert '# A' in SlideRenderer().markdown(deck), 'slides markdown broken'; \
		exec('try:\n asyncio.run(SlideRenderer().pptx(deck))\nexcept ImportError as e:\n assert \"tempest-common[slides]\" in str(e), e\nelse:\n raise AssertionError(\"pptx without python-pptx\")'); \
		from $(PACKAGE).share import SharePreviewSchema, render_qr, render_share_page; \
		assert 'og:title' in render_share_page(SharePreviewSchema(title='t', description='d', redirect_url='https://a.example.com'), url='https://a.example.com', image_url=None), 'share page broken'; \
		exec('try:\n render_qr(\"x\")\nexcept ImportError as e:\n assert \"tempest-common[image]\" in str(e), e\nelse:\n raise AssertionError(\"render_qr without segno\")'); \
		exec('try:\n from $(PACKAGE).spreadsheet import read_xlsx\n read_xlsx(b\"\")\nexcept ImportError as e:\n assert \"tempest-common[spreadsheet]\" in str(e), e\nelse:\n raise AssertionError(\"read_xlsx without openpyxl\")'); \
		from $(PACKAGE).metrics import DependencyMetrics, LoopLagMonitor, MetricsUtils, PrometheusSink, RecordingSink, RedisInfoProbe, RedisLatencyStore, timed; \
		assert importlib.util.find_spec('psutil') is None, 'psutil leaked into the base install'; \
		assert importlib.util.find_spec('prometheus_client') is None, 'prometheus_client leaked into the base install'; \
		rec = RecordingSink(); \
		timed('svc', op='x', sink=rec)(lambda: None)(); \
		assert [r.key for r in rec.records] == ['svc.x'], 'timed broken'; \
		exec('try:\n MetricsUtils.cpu()\nexcept ImportError as e:\n assert \"tempest-common[metrics]\" in str(e), e\nelse:\n raise AssertionError(\"MetricsUtils without psutil\")'); \
		exec('try:\n PrometheusSink(None)\nexcept ImportError as e:\n assert \"tempest-common[prometheus]\" in str(e), e\nelse:\n raise AssertionError(\"PrometheusSink without prometheus_client\")'); \
		print('Smoke OK (base) · version =', m.__version__)"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "import importlib.util; \
		from $(PACKAGE).email import EmailAttachment, EmailUtils; \
		assert importlib.util.find_spec('aiosmtplib') is None, 'aiosmtplib leaked into the base install'; \
		assert EmailAttachment('a.pdf', b'x').resolved_content_type == 'application/pdf', 'attachment broken'; \
		assert EmailUtils('h', 25, from_addr='a@example.com', enabled=False).enabled is False, 'disabled mailer broken'; \
		exec('try:\n EmailUtils(\"h\", 25, from_addr=\"a@example.com\")\nexcept ImportError as e:\n assert \"tempest-common[email]\" in str(e), e\nelse:\n raise AssertionError(\"EmailUtils without aiosmtplib\")'); \
		print('Smoke OK (email without the extra)')"
	uv pip install --python /tmp/$(PACKAGE)-smoke/bin/python --quiet "$$(ls dist/*.whl)[image]"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "import io; from PIL import Image; \
		from $(PACKAGE).images import decode_image; \
		buf = io.BytesIO(); Image.new('RGB', (4, 4)).save(buf, format='PNG'); \
		assert decode_image(buf.getvalue()).size == (4, 4), 'decode broken'; \
		from $(PACKAGE).share import render_qr; \
		assert render_qr('x', logo=buf.getvalue()).startswith(b'\x89PNG'), 'qr broken'; \
		print('Smoke OK ([image])')"
	uv pip install --python /tmp/$(PACKAGE)-smoke/bin/python --quiet "$$(ls dist/*.whl)[password,jwt]"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "from $(PACKAGE).security import PasswordUtils, PasswordTooLongError, JWTUtils, DeferredJWTUtils; \
		import datetime; \
		p = PasswordUtils(rounds=4); \
		assert p.verify('hunter2', p.hash('hunter2')), 'bcrypt broken'; \
		exec('try:\n p.hash(\"a\" * 73)\nexcept PasswordTooLongError as e:\n assert e.details == {\"max_bytes\": 72, \"length_bytes\": 73}, e.details\nelse:\n raise AssertionError(\"73 bytes hashed\")'); \
		j = JWTUtils('x' * 32); \
		assert j.decode(j.encode({'sub': 'u'}))['sub'] == 'u', 'jwt broken'; \
		late = DeferredJWTUtils(); \
		assert late.decode_or_none(j.encode({'sub': 'u'})) is None, 'deferred jwt accepted a token without a key'; \
		late.bind('x' * 32); \
		assert late.decode(j.encode({'sub': 'u'}))['sub'] == 'u', 'deferred jwt broken'; \
		assert JWTUtils('x' * 32, default_ttl=datetime.timedelta(seconds=-1)).decode_or_none(j.encode({'sub': 'u'}, ttl=datetime.timedelta(seconds=-1))) is None, 'expiry broken'; \
		print('Smoke OK ([password,jwt])')"
	uv pip install --python /tmp/$(PACKAGE)-smoke/bin/python --quiet "$$(ls dist/*.whl)[email]"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "import asyncio; \
		from $(PACKAGE).testing import FakeEmailUtils; \
		m = FakeEmailUtils(); asyncio.run(m.send('a@example.com', 's', 'b')); \
		assert m.outbox[0].subject == 's', 'fake mailer broken'; \
		print('Smoke OK ([email])')"
	uv pip install --python /tmp/$(PACKAGE)-smoke/bin/python --quiet "$$(ls dist/*.whl)[metrics,prometheus]"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "from prometheus_client import CollectorRegistry; \
		from $(PACKAGE).metrics import MetricsUtils, PrometheusSink; \
		registry = CollectorRegistry(); \
		PrometheusSink(registry, namespace='app').record('a.b', 5.0); \
		assert registry.get_sample_value('app_a_b_duration_seconds_count', {'outcome': 'ok'}) == 1.0, 'prometheus sink broken'; \
		assert MetricsUtils.memory().total_bytes > 0, 'psutil broken'; \
		print('Smoke OK ([metrics,prometheus])')"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "from $(PACKAGE).security.oauth import GoogleOAuthClient, OIDCTokenVerifier, generate_oauth_state; \
		url = GoogleOAuthClient(client_id='id', client_secret='s', redirect_uri='https://a/cb').build_authorize_url(state=generate_oauth_state()); \
		assert url.startswith('https://accounts.google.com/') and 'client_secret' not in url, 'authorize url broken'; \
		exec('try:\n OIDCTokenVerifier(\"i\", \"u\")\nexcept ImportError as e:\n assert \"tempest-common[oauth]\" in str(e), e\nelse:\n raise AssertionError(\"OIDCTokenVerifier without cryptography\")')"
	uv pip install --python /tmp/$(PACKAGE)-smoke/bin/python --quiet "$$(ls dist/*.whl)[oauth]"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "import asyncio, json, httpx, jwt; \
		from cryptography.hazmat.primitives.asymmetric import rsa; \
		from $(PACKAGE).http import HTTPClient; \
		from $(PACKAGE).security.oauth import OIDCTokenVerifier; \
		key = rsa.generate_private_key(65537, 2048); \
		jwk = {**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())), 'kid': 'k', 'use': 'sig'}; \
		http = HTTPClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={'keys': [jwk]}))); \
		token = jwt.encode({'iss': 'i', 'sub': 'u', 'azp': 'api', 'exp': 4102444800}, key, algorithm='RS256', headers={'kid': 'k'}); \
		assert asyncio.run(OIDCTokenVerifier('i', 'https://i/certs', http_client=http).verify(token, accepted_audiences=['api']))['sub'] == 'u', 'oidc verify broken'; \
		print('Smoke OK ([oauth])')"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "import asyncio; \
		from $(PACKAGE).webpush import WebPushDispatcher, WebPushSubscriptionSchema; \
		push = WebPushDispatcher('k', vapid_subject='mailto:a@b.co'); \
		subscription = WebPushSubscriptionSchema(endpoint='https://127.0.0.1/p', keys={'p256dh': 'p', 'auth': 'a'}); \
		exec('try:\n asyncio.run(push.send(subscription, \"x\"))\nexcept ImportError as e:\n assert \"tempest-common[webpush]\" in str(e), e\nelse:\n raise AssertionError(\"WebPushDispatcher without pywebpush\")')"
	uv pip install --python /tmp/$(PACKAGE)-smoke/bin/python --quiet "$$(ls dist/*.whl)[webpush]"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "import asyncio; \
		from $(PACKAGE).webpush import WebPushDispatcher, WebPushSubscriptionSchema; \
		subscription = WebPushSubscriptionSchema(endpoint='https://127.0.0.1/p', keys={'p256dh': 'p', 'auth': 'a'}); \
		assert asyncio.run(WebPushDispatcher('k', vapid_subject='mailto:a@b.co').send_many([subscription], 'x')) == ['https://127.0.0.1/p'], 'loopback endpoint not refused'; \
		print('Smoke OK ([webpush])')"
	@rm -rf /tmp/$(PACKAGE)-smoke

version: ## Print the version recorded in pyproject.toml and __init__.py
	@printf "pyproject.toml: "
	@grep -E '^version =' pyproject.toml | head -1
	@printf "__init__.py:    "
	@grep -E "^__version__" $(PACKAGE)/__init__.py | head -1

## ---------- release ----------

# Same flow as tempest-fastapi-sdk: refuse a dirty tree and a CHANGELOG
# without the entry, bump both version files, run every gate, stage uv.lock
# (the bump invalidates it and `uv run` re-locks it), commit and tag.
release: ## Bump versions, run every gate, commit and tag. Usage: make release VERSION=0.2.0 SUBJECT="assunto"
	@test -n "$(VERSION)" || (echo 'Usage: make release VERSION=0.2.0 SUBJECT="assunto"'; exit 1)
	@if [ -n "$$(git status --porcelain)" ]; then \
		echo "Working tree dirty. Commit or stash first."; exit 1; \
	fi
	@grep -q '^## \[$(VERSION)\]' CHANGELOG.md || \
		(echo "CHANGELOG.md has no '## [$(VERSION)]' entry. Write it before releasing."; exit 1)
	@echo "Bumping pyproject.toml and $(PACKAGE)/__init__.py to $(VERSION)"
	sed -i -E 's/^version = "[^"]+"/version = "$(VERSION)"/' pyproject.toml
	sed -i -E 's/^__version__: str = "[^"]+"/__version__: str = "$(VERSION)"/' $(PACKAGE)/__init__.py
	$(MAKE) check
	$(MAKE) audit
	$(MAKE) docs-build
	$(MAKE) smoke
	git add pyproject.toml $(PACKAGE)/__init__.py uv.lock
	@if [ -n "$(SUBJECT)" ]; then \
		git commit -m "feat: v$(VERSION) — $(SUBJECT)"; \
	else \
		echo "No SUBJECT given; using the generic message."; \
		git commit -m "chore: release v$(VERSION)"; \
	fi
	git tag "v$(VERSION)"
	@echo
	@echo "Ready to push. Review with \`git show v$(VERSION)\` then:"
	@echo "    git push origin main"
	@echo "    git push origin v$(VERSION)"
	@echo "    make publish VERSION=$(VERSION)"
	@echo "    make docs-deploy"

# Run from a clean checkout of the pushed tag. The PyPI token (scoped to
# tempest-common) is typed at the prompt or piped on stdin, never exported:
# the checks run third-party code the lock does not bind (pip-audit, the
# build backend, twine), so the script refuses to start with
# `UV_PUBLISH_TOKEN` in its environment and hands the token to the
# `uv publish` child alone. DRY_RUN=1 runs every check and the build, skips
# the upload and the GitHub Release, asks for no token, and reports a tag
# not yet on origin instead of refusing.
publish: ## Check, build, upload to PyPI and create the GitHub Release. Usage: make publish VERSION=0.2.0 [DRY_RUN=1]
	@test -n "$(VERSION)" || (echo 'Usage: make publish VERSION=0.2.0 [DRY_RUN=1]'; exit 1)
	uv run --no-project python scripts/publish.py --version $(VERSION) $(if $(DRY_RUN),--dry-run)

## ---------- docs ----------

docs-serve: ## Serve mkdocs with live reload at http://127.0.0.1:8000
	uv run --group docs mkdocs serve

docs-build: ## Build the static docs site into ./site/ (strict — fails on warnings)
	uv run --group docs mkdocs build --strict

# Builds once (strict, both locales) and pushes that directory to gh-pages,
# which Pages serves as "Deploy from a branch". DRY_RUN=1 skips the push.
docs-deploy: ## Build the docs (strict) and push the site to gh-pages. Usage: make docs-deploy [DRY_RUN=1]
	uv run --no-project python scripts/deploy_docs.py $(if $(DRY_RUN),--dry-run)

## ---------- housekeeping ----------

clean: ## Remove caches, build artifacts and the built site
	rm -rf dist build *.egg-info site
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
