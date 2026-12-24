---
description: "How to install tempest-common with uv or pip, what the base brings and what each extra adds."
---

# Installation

Python **3.12 or newer**.

=== "uv"

    ```bash
    uv add tempest-common
    ```

=== "pip"

    ```bash
    pip install tempest-common
    ```

The base brings only four dependencies, with no upper bound (a cap here
would cap the lock of every project that installs the package):

| Dependency | Floor |
| --- | --- |
| `pydantic` | `>=2.13.5` |
| `httpx` | `>=0.28.1` |
| `typing-extensions` | `>=4.16.0` |
| `tzdata` | `>=2025.2` |

## The `[image]` extra

`tempest_common.images` (`decode_image`, `strip_image_metadata`) uses Pillow,
and the renderers of [`tempest_common.share`](share.md) (card, QR code with a
logo and frame) use Pillow and `segno`. Both stay out of the base:

```bash
uv add "tempest-common[image]"
```

Without the extra, `import tempest_common.images` works; Pillow is only
imported on the first call of either function.

## The `[totp]` extra

`tempest_common.security.TOTPHelper` uses `pyotp`, and the provisioning QR
code uses `segno`. Both stay out of the base:

```bash
uv add "tempest-common[totp]"
```

Without the extra, `import tempest_common.security` works; each one is only
imported on the first call that needs it.

## The `[password]` and `[jwt]` extras

`tempest_common.security.PasswordUtils` uses `bcrypt` (the `[password]`
extra) and `tempest_common.security.JWTUtils` uses PyJWT (the `[jwt]`
extra), with the floors of `tempest-fastapi-sdk`'s `[auth]` extra:

```bash
uv add "tempest-common[password,jwt]"
```

Without them, `import tempest_common.security` works; instantiating the
class raises `ImportError` naming the extra.

## The `[oauth]` extra

`tempest_common.security.oauth.OIDCTokenVerifier` uses PyJWT with
`cryptography`, which checks the realm's RS256 signature, with the floors of
`tempest-fastapi-sdk`'s `[oidc]` extra:

```bash
uv add "tempest-common[oauth]"
```

The Google and GitHub clients and `OIDCProvider` need no extra.

## The `[redis]` extra

`tempest_common.cache.AsyncRedisManager` uses `redis` (`redis.asyncio`),
with the floor of `tempest-fastapi-sdk`'s `[cache]` extra:

```bash
uv add "tempest-common[redis]"
```

Without the extra, `import tempest_common.cache` works; `connect()` raises
`ImportError` naming both `tempest-common[redis]` and
`tempest-fastapi-sdk[cache]`.

## The `[pdf]`, `[pdf-read]`, `[pdf-layout]` and `[spreadsheet]` extras

`tempest_common.pdf` and `tempest_common.spreadsheet` are lazy and keep
each optional library in its own extra, matching `tempest-fastapi-sdk`'s
floors:

```bash
uv add "tempest-common[pdf]"         # weasyprint, jinja2, segno
uv add "tempest-common[pdf-read]"    # pypdf
uv add "tempest-common[pdf-layout]"  # pdfplumber
uv add "tempest-common[spreadsheet]" # openpyxl
```

WeasyPrint also requires Pango and fontconfig from the operating system;
the Google Sheets CSV path (`read_google_sheet`, `read_google_sheet_as`)
and every schema/formatter work on the base install.

## The `[kurrentdb]` extra

`tempest_common.eventsourcing.KurrentDBEventStore` uses `kurrentdbclient`,
with the floor of `tempest-fastapi-sdk`'s `[kurrentdb]` extra:

```bash
uv add "tempest-common[kurrentdb]"
```

Without the extra, `import tempest_common.eventsourcing` works;
`KurrentDBEventStore.from_uri(...)` raises `ImportError` naming
`tempest-common[kurrentdb]`.
## The `[email]` extra

`tempest_common.email.EmailUtils` imports `aiosmtplib` when instantiated and
Jinja2 on the first `render_template`, with the floors of
`tempest-fastapi-sdk`'s `[email]` extra:

```bash
uv add "tempest-common[email]"
```

Without the extra, `import tempest_common.email` works; `EmailUtils(...)`
raises `ImportError` naming `tempest-common[email]`.

## The `[slides]` and `[slides-mermaid]` extras

`tempest_common.slides` imports each engine on the first render, with
`tempest-fastapi-sdk`'s floors:

```bash
uv add "tempest-common[slides]"          # weasyprint, jinja2, python-pptx, python-docx, markdown
uv add "tempest-common[slides-mermaid]"  # playwright
uv run playwright install chromium       # the browser [slides-mermaid] drives
```

The parsers (`parse_slides`, `parse_answer_key`) and the schemas work on the
base install. `[slides-mermaid]` stays out of `[all]`, because it needs a
browser download.

## The `[s3]` and `[storage-encryption]` extras

`tempest_common.storage` imports `minio` when `AsyncS3Client` is
instantiated, and `cryptography` when `LocalObjectCipher` is, with the floors
of `tempest-fastapi-sdk`'s extras:

```bash
uv add "tempest-common[s3]"                  # minio
uv add "tempest-common[storage-encryption]"  # cryptography
```

Without the extra, `import tempest_common.storage` works; `AsyncS3Client(...)`
raises `ImportError` naming `tempest-common[s3]`.

`[storage-encryption]` also serves `RSAWebhookSignatureVerifier`
([webhooks](webhooks.md)).

## The `[sentry]` extra

`tempest_common.redaction.init_sentry` imports `sentry-sdk` when there is a
DSN, with the floor of `tempest-fastapi-sdk`'s `[sentry]` extra:

```bash
uv add "tempest-common[sentry]"
```

Without the extra, `init_sentry` with a DSN raises `ImportError` naming
`tempest-common[sentry]`; without a DSN it is not needed.
## The `[metrics]` and `[prometheus]` extras

`tempest_common.metrics` works with the base install. `[metrics]` brings
`psutil` and `nvidia-ml-py` for `MetricsUtils` and the machine and process
probes; `[prometheus]`, `prometheus-client` for `PrometheusSink`. The floors
are the ones of the extras with the same name in `tempest-fastapi-sdk`:

```bash
uv add "tempest-common[metrics]"     # psutil, nvidia-ml-py
uv add "tempest-common[prometheus]"  # prometheus-client
```

Without the extra, `import tempest_common.metrics` works;
`MetricsUtils.cpu()` and `PrometheusSink(...)` raise `ImportError` naming the
extra.

## Checking

```python
import tempest_common
from tempest_common.text import FuzzyIndex

print(tempest_common.__version__)
index: FuzzyIndex[int] = FuzzyIndex([("São Paulo", 1)])
print(index.search("sao paolo")[0].value)  # 1
```

## The `[webpush]` extra

`tempest_common.webpush.WebPushDispatcher` uses `pywebpush`, imported by the
first send, with the floor of `tempest-fastapi-sdk`'s `[webpush]` extra:

```bash
uv add "tempest-common[webpush]"
```

## Recap

- `uv add tempest-common` installs the base (`pydantic`, `httpx`, `typing-extensions` and `tzdata`).
- `uv add tempest-common` installs the base: `pydantic`, `httpx`, `typing-extensions` and `tzdata`.
- `[image]` adds Pillow and `segno` for `tempest_common.images` and the
  renderers of `tempest_common.share`.
- `[email]` adds `aiosmtplib` and Jinja2 for `tempest_common.email`.
- `[totp]` adds `pyotp` and `segno` for TOTP.
- `[password]` adds `bcrypt`, and `[jwt]` PyJWT.
- `[oauth]` adds PyJWT and `cryptography` for `OIDCTokenVerifier`.
- `[webpush]` adds `pywebpush` and `cryptography` for `WebPushDispatcher`.
- `[redis]` adds `redis` for `tempest_common.cache`.
- `[kurrentdb]` adds `kurrentdbclient` for `KurrentDBEventStore`.
- `[s3]` and `[storage-encryption]` add `minio` and `cryptography` for `tempest_common.storage`.
- `[pdf]`, `[pdf-read]` and `[pdf-layout]` add WeasyPrint/Jinja2/segno, `pypdf` and `pdfplumber` for `tempest_common.pdf`; `[spreadsheet]` adds `openpyxl`.
- `[slides]` adds WeasyPrint/Jinja2, `python-pptx`, `python-docx` and `markdown` for `tempest_common.slides`; `[slides-mermaid]` adds Playwright (out of `[all]`).
- `[sentry]` adds `sentry-sdk` for `init_sentry`.
- `[metrics]` adds `psutil` and `nvidia-ml-py`, and `[prometheus]` adds `prometheus-client`, for `tempest_common.metrics`.
