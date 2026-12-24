---
description: "EmailUtils from the [email] extra: send transactional e-mail over SMTP, with attachments, bulk sending and Jinja2 templates, without a web framework."
---

# E-mail

!!! info "Needs the extra"
    `uv add "tempest-common[email]"` (brings `aiosmtplib` and `jinja2`)

Sending an e-mail from a worker, a script or a Django project should not
require FastAPI. `tempest_common.email` has the whole `EmailUtils` of
`tempest-fastapi-sdk`, without a framework: text and HTML messages,
attachments from disk or memory, bulk sending and templates per language.

## Complete example

The example uses `FakeEmailUtils`, an `EmailUtils` whose messages land in a
list instead of an SMTP server. In production replace the `mailer` line with
`EmailUtils("smtp.example.com", 587, from_addr=..., ...)`: the rest of the
code stays the same.

```python
import asyncio
import tempfile
from pathlib import Path

from tempest_common.email import EmailAttachment, EmailUtils
from tempest_common.testing import FakeEmailUtils


async def send_welcome(mailer: EmailUtils, to: str, name: str) -> None:
    html: str = mailer.render_template("welcome.html", {"name": name})
    await mailer.send(
        to,
        "Welcome!",
        f"Welcome, {name}!",
        html=html,
        attachments=[EmailAttachment("terms.pdf", b"%PDF-1.4 ...")],
    )


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "welcome.html").write_text(
            "<p>Welcome, {{ name }}!</p>", encoding="utf-8"
        )
        mailer = FakeEmailUtils(template_dir=tmp)
        await send_welcome(mailer, "ana@example.com", "Ana <3")
        message = mailer.outbox[0]
        print(message.to)  # ('ana@example.com',)
        print(message.html)  # <p>Welcome, Ana &lt;3!</p>


asyncio.run(main())
```

What happened:

1. `render_template` found `welcome.html` in `template_dir` and escaped the
   `<` in the name — autoescape covers `.html`, `.htm` and `.xml`.
2. `send` got the plain text and the HTML; the text always goes, the HTML
   becomes the `multipart` alternative.
3. `EmailAttachment` carried bytes from memory. The `Content-Type` comes from
   the file name (`application/pdf` here), and you can mix `Path` in the same
   list.

## Port and TLS

| Port | Mode | `use_tls` | `use_starttls` |
| --- | --- | --- | --- |
| `587` | STARTTLS: connects in plain text and upgrades | `False` | `True` (default) |
| `465` | Implicit TLS: encrypted from the first byte | `True` | ignored |

STARTTLS is **opportunistic** by default: when the server does not advertise
it, the session goes on in plain text, which is what lets MailHog work in
development. In production turn on `require_tls=True`: a server (or someone on
the path) that does not advertise STARTTLS is refused before any `AUTH` or
`MAIL FROM`.

## When the server does not answer

Every transport failure (a host that does not resolve, a refused connection, a
broken handshake, a rejected login, a refused message) is
`EmailDeliveryError`, `503` with `code="EMAIL_UNAVAILABLE"`:

```python
import asyncio

from tempest_common.email import EmailDeliveryError, EmailUtils


async def main() -> None:
    mailer = EmailUtils("127.0.0.1", 1, from_addr="no-reply@example.com")
    try:
        await mailer.send("ana@example.com", "Hi", "Hello, Ana")
    except EmailDeliveryError as error:
        print(error.status_code, error.code)  # 503 EMAIL_UNAVAILABLE


asyncio.run(main())
```

Before raising, the mailer logs the failure once at `ERROR`, on the
`tempest_common.email.client` logger, with the host, the port and the SMTP
code, never the recipient. A network failure chains the original error as
`__cause__`; a refusal the server answered goes without it, because the reply
can quote the address.

With `tempest-fastapi-sdk` installed, what comes out is the HTTP class it
registers. See [Errors](errors.md).

## Many people: `send_many`

`send` opens one connection per message. `send_many` opens one per batch of
`batch_size` recipients, at most `max_concurrency` at a time, and returns a
`BulkEmailReport`: `delivered`, `permanent` (`5xx` refusal, the mailbox does
not exist: drop it) and `transient` (`4xx`, full or greylisted: try later).
One recipient's refusal never raises; a failure of the whole operation raises
`EmailDeliveryError`.

## Templates per language

The lookup stops at the first one that exists:

1. `template_dir/<locale>/<name>`
2. `template_dir/<name>`
3. the directories packages registered, under `<locale>` and at their root

Step 3 is for whoever **distributes** a package with ready-made e-mails.
`register_bundled_templates` registers the directory once per process, and
any mailer then finds its templates after the project's own:

```python
import tempfile
from pathlib import Path

from tempest_common.email import register_bundled_templates
from tempest_common.testing import FakeEmailUtils

with tempfile.TemporaryDirectory() as tmp:
    for locale, text in (("pt-BR", "Ativar conta"), ("en-US", "Activate account")):
        (Path(tmp) / locale).mkdir()
        (Path(tmp) / locale / "activation.txt").write_text(text, encoding="utf-8")
    register_bundled_templates(tmp, default_locale="pt-BR")
    mailer = FakeEmailUtils()
    print(mailer.render_template("activation.txt", {}))  # Ativar conta
    print(mailer.render_template("activation.txt", {}, locale="en-US"))  # Activate account
```

Register at import or startup: each mailer keeps the Jinja environment of a
language after its first render, and a directory registered later is not seen
by it.

## Integration switched off

`EmailUtils(..., enabled=False)` builds a mailer for an environment without
e-mail: `send` and `send_many` raise `IntegrationDisabledError` (`503`,
`details={"integration": "email"}`) before building the message, and the
`[email]` extra is not required. `require_enabled()` runs that check alone, to
decide before a side effect.

## Recap

- `EmailUtils.send` sends one message; `send_many`, the same one to many.
- `require_tls=True` in production on port `587`.
- A transport failure is `EmailDeliveryError`; an unreadable attachment is the
  original `OSError`, because the mistake is the caller's.
- In tests, `FakeEmailUtils` from `tempest_common.testing`: `outbox`,
  `sent_to(address)` and `fail_next(error)`.
