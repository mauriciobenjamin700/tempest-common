---
description: "EmailUtils do extra [email]: enviar e-mail transacional por SMTP, com anexos, envio em lote e templates Jinja2, sem framework web."
---

# E-mail

!!! info "Precisa do extra"
    `uv add "tempest-common[email]"` (traz `aiosmtplib` e `jinja2`)

Mandar um e-mail de um worker, de um script ou de um projeto Django não
deveria exigir o FastAPI. `tempest_common.email` tem o `EmailUtils` do
`tempest-fastapi-sdk` inteiro, sem framework: mensagem com texto e HTML,
anexos do disco ou da memória, envio para muita gente e templates por idioma.

## Exemplo completo

O exemplo usa o `FakeEmailUtils`, que é um `EmailUtils` cujas mensagens caem
numa lista em vez de num servidor SMTP. Em produção troque a linha do
`mailer` por `EmailUtils("smtp.example.com", 587, from_addr=..., ...)`: o
resto do código é o mesmo.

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
        "Bem-vinda!",
        f"Bem-vinda, {name}!",
        html=html,
        attachments=[EmailAttachment("termos.pdf", b"%PDF-1.4 ...")],
    )


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "welcome.html").write_text(
            "<p>Bem-vinda, {{ name }}!</p>", encoding="utf-8"
        )
        mailer = FakeEmailUtils(template_dir=tmp)
        await send_welcome(mailer, "ana@example.com", "Ana <3")
        message = mailer.outbox[0]
        print(message.to)  # ('ana@example.com',)
        print(message.html)  # <p>Bem-vinda, Ana &lt;3!</p>


asyncio.run(main())
```

O que aconteceu:

1. `render_template` achou `welcome.html` no `template_dir` e escapou o `<`
   do nome — o autoescape vale para `.html`, `.htm` e `.xml`.
2. `send` recebeu o texto puro e o HTML; o texto vai sempre, o HTML vira a
   alternativa `multipart`.
3. O `EmailAttachment` levou os bytes da memória. O `Content-Type` sai do
   nome do arquivo (`application/pdf` aqui), e você também pode misturar
   `Path` na mesma lista.

## Porta e TLS

| Porta | Modo | `use_tls` | `use_starttls` |
| --- | --- | --- | --- |
| `587` | STARTTLS: conecta em texto e faz upgrade | `False` | `True` (padrão) |
| `465` | TLS implícito: cifrado desde o primeiro byte | `True` | ignorado |

O STARTTLS é **oportunístico** por padrão: se o servidor não anuncia, a
sessão segue em texto, e é isso que deixa o MailHog funcionar em
desenvolvimento. Em produção ligue `require_tls=True`: um servidor (ou alguém
no meio do caminho) que não anuncia STARTTLS recebe a recusa antes de
qualquer `AUTH` ou `MAIL FROM`.

## Quando o servidor não atende

Toda falha de transporte (host que não resolve, conexão recusada, handshake
quebrado, login negado, mensagem recusada) é `EmailDeliveryError`, `503` com
`code="EMAIL_UNAVAILABLE"`:

```python
import asyncio

from tempest_common.email import EmailDeliveryError, EmailUtils


async def main() -> None:
    mailer = EmailUtils("127.0.0.1", 1, from_addr="no-reply@example.com")
    try:
        await mailer.send("ana@example.com", "Oi", "Olá, Ana")
    except EmailDeliveryError as error:
        print(error.status_code, error.code)  # 503 EMAIL_UNAVAILABLE


asyncio.run(main())
```

Antes de levantar, o mailer registra a falha uma vez em `ERROR`, no logger
`tempest_common.email.client`, com host, porta e o código SMTP, nunca com o
destinatário.
Falha de rede leva o erro original em `__cause__`; recusa respondida pelo
servidor sai sem ele, porque a resposta pode citar o endereço.

Com o `tempest-fastapi-sdk` instalado, quem sai é a classe HTTP que ele
registra. Veja [Erros](errors.md).

## Muita gente: `send_many`

`send` abre uma conexão por mensagem. `send_many` abre uma por lote de
`batch_size` destinatários, no máximo `max_concurrency` ao mesmo tempo, e
devolve um `BulkEmailReport`: `delivered`, `permanent` (recusa `5xx`, a caixa
não existe: tire da base) e `transient` (`4xx`, cheia ou em greylisting:
tente depois). Recusa de um destinatário nunca levanta; falha da operação
inteira levanta `EmailDeliveryError`.

## Templates por idioma

A busca para no primeiro que existir:

1. `template_dir/<locale>/<nome>`
2. `template_dir/<nome>`
3. as pastas registradas por pacotes, no `<locale>` e na raiz

O passo 3 é para quem **distribui** um pacote com e-mails prontos.
`register_bundled_templates` registra a pasta uma vez por processo, e qualquer
mailer passa a achar os templates depois dos do projeto:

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

Registre na importação ou na subida: cada mailer guarda o ambiente do Jinja
por idioma no primeiro render, e uma pasta registrada depois disso não é
vista por ele.

## Integração desligada

`EmailUtils(..., enabled=False)` monta um mailer para um ambiente sem e-mail:
`send` e `send_many` levantam `IntegrationDisabledError` (`503`,
`details={"integration": "email"}`) antes de montar a mensagem, e o extra
`[email]` não é exigido. `require_enabled()` faz só essa checagem, para
decidir antes de um efeito colateral.

## Recapitulando

- `EmailUtils.send` manda uma mensagem; `send_many`, a mesma para muitos.
- `require_tls=True` em produção com a porta `587`.
- Falha de transporte é `EmailDeliveryError`; anexo ilegível é o `OSError`
  original, porque o erro é de quem chamou.
- Nos testes, `FakeEmailUtils` de `tempest_common.testing`: `outbox`,
  `sent_to(endereço)` e `fail_next(erro)`.
