---
description: "RedactionPolicy, RedactionFilter e make_sentry_before_send: esconder senha, token, e-mail e URL de capacidade antes que cheguem ao log ou ao Sentry."
---

# Redação de credenciais

Um log que grava `Authorization: Bearer eyJ...` entrega o token para quem lê
o log. `tempest_common.redaction` esconde credenciais **antes** de o registro
sair do processo: no log, no Sentry, ou em qualquer texto que você passe.

## A política

`RedactionPolicy` descreve o que esconder, de dois jeitos:

- **pelo nome da chave**: `password`, `token`, `authorization`, `api_key`...
  (`DEFAULT_REDACT_KEYS`), e as que você somar em `extra_keys`;
- **pelo formato do valor**: e-mail, `Bearer ...`, JWT e o token das URLs
  de capacidade (`DEFAULT_REDACT_PATTERNS`), mais `extra_patterns`.

```python
from tempest_common.redaction import RedactionPolicy

policy = RedactionPolicy(extra_keys=("cpf",))

print(policy.redact_text("contato: ana@example.com"))  # contato: [REDACTED]
print(policy.redact_value({"user": "ana", "password": "x", "cpf": "123"}))  # {'user': 'ana', 'password': '[REDACTED]', 'cpf': '[REDACTED]'}
print(policy.is_sensitive_key("X-Api-Key"))  # True
```

CPF, CNPJ e telefone precisam de dígito verificador, que um padrão de texto
não confere: para eles use a
[`BrazilianRedactionPolicy`](br.md#esconder-documento-e-telefone-em-texto-livre).

Para mostrar um pedaço reconhecível de um valor, em vez de apagá-lo inteiro,
use a [máscara de exibição](masking.md).

`redact_value` devolve uma cópia e desce em dict, lista e tupla;
`redact_in_place` reescreve o próprio objeto.

## No log: `RedactionFilter`

`RedactionFilter` aplica a política ao `LogRecord` antes de qualquer
formatter: mensagem, argumentos, campos de `extra`, traceback e
`stack_info`.

```python
import io
import logging

from tempest_common.redaction import RedactionFilter, RedactionPolicy

stream = io.StringIO()
handler = logging.StreamHandler(stream)
handler.addFilter(RedactionFilter(RedactionPolicy()))

logger = logging.getLogger("docs.redaction")
logger.propagate = False
logger.addHandler(handler)
logger.warning("login falhou para %s", "ana@example.com")

print(stream.getvalue().strip())  # login falhou para [REDACTED]
```

!!! warning "No handler, não no logger"
    Filtro de logger não roda para registro propagado de um logger filho;
    filtro de handler roda. Por isso o filtro vai no handler, e o
    [`configure_logging(redact=True)`](logging.md) o pendura em todo handler
    que instala.

## No Sentry: `make_sentry_before_send`

O `EventScrubber` do Sentry esconde valor pelo **nome da chave**. Um token
sem chave própria, como o header dentro do `scope` de uma variável de frame,
passa direto. `make_sentry_before_send` roda a política sobre toda string do
evento, em qualquer profundidade, e escreve `[Filtered]` como o próprio
Sentry.

```python
from tempest_common.redaction import make_sentry_before_send

before_send = make_sentry_before_send()
event: dict[str, object] = {"extra": {"header": "Bearer abc.def.ghi"}}

print(before_send(event, {}))  # {'extra': {'header': '[Filtered]'}}
```

Num projeto real: `sentry_sdk.init(dsn=..., before_send=make_sentry_before_send())`.
Nada aqui importa `sentry_sdk`; o callback só precisa do formato do evento.

!!! info "Par de header do `scope` ASGI"
    Nos vars do frame, o `scope` traz os headers como pares
    `["b'cookie'", "b'...'"]`: o nome é o item vizinho, não chave de dict, e
    o valor de `Cookie` ou `X-Token` não tem formato que um padrão de texto
    reconheça. Por isso `redact_in_place` (e `redact_value`) lê toda lista ou
    tupla de dois itens cujo primeiro é um nome sensível como par
    `(nome, valor)` e troca o valor inteiro, mantendo o tipo
    (`b'[Filtered]'`, `bytes`, `str`). A política padrão do Sentry soma o
    fragmento `session` às chaves, então `tempest_session=...` citado em
    texto também some.

## URLs de capacidade

`redact_capability_url` esconde o token de rota como `/activate/{token}` e o
valor de `signature=` / `*token=` na query string.

```python
from tempest_common.redaction import redact_capability_url

print(redact_capability_url("/auth/activate/abc123?next=/home"))  # /auth/activate/[REDACTED]?next=/home
print(redact_capability_url("/files/a.pdf?signature=f00&expires=1"))  # /files/a.pdf?signature=[REDACTED]&expires=1
```

## Recapitulando

- `RedactionPolicy`: chave sensível pelo nome, valor sensível pelo formato.
- `RedactionFilter` vai no **handler**.
- `make_sentry_before_send()` cobre o que o `EventScrubber` não vê.
- O `tempest-fastapi-sdk` reexporta estes mesmos objetos em
  `tempest_fastapi_sdk.core`.
