---
description: "RedactionPolicy, RedactionFilter e init_sentry, redact_request_url, describe_exception e safe_exc_info: esconder senha, token, e-mail e o valor recusado antes que cheguem ao log ou ao Sentry."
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

O valor que uma validação recusou também some. O callback lê a exceção no
`hint` do Sentry e troca o texto dela pelo resumo do
[`describe_exception`](#excecao-sem-o-valor-recusado), em toda a cadeia e nas
variáveis dos frames. Num log sem exceção (`logger.error(f"recusado: {error}")`),
ele esconde o `input_value`.

!!! warning "A variável local com nome inocente continua indo"
    O Sentry manda as variáveis de cada frame. Um valor em `apelido` ou em
    `payload["obs"]` não tem nome sensível nem formato conhecido, e passa. Se o
    seu serviço lida com dado assim, passe `include_local_variables=False` ao
    `sentry_sdk.init`.

## URLs de capacidade

`redact_capability_url` esconde o token de rota como `/activate/{token}` e o
valor de `signature=` / `*token=` na query string.

```python
from tempest_common.redaction import redact_capability_url

print(redact_capability_url("/auth/activate/abc123?next=/home"))  # /auth/activate/[REDACTED]?next=/home
print(redact_capability_url("/files/a.pdf?signature=f00&expires=1"))  # /files/a.pdf?signature=[REDACTED]&expires=1
```

### A URL inteira de um request: `redact_request_url`

Outras credenciais viajam na query: `code` e `state` no callback do OAuth,
`ticket` num stream, `token` num WebSocket. `redact_request_url` esconde as
quatro **e** faz o que `redact_capability_url` faz. Use-a em todo path ou query
antes de escrever num log, num trace ou num relatório de erro:

```python
from tempest_common.redaction import redact_request_url, register_credential_query_keys

print(redact_request_url("/auth/callback?code=4/0Ab&state=xyz"))  # /auth/callback?code=[REDACTED]&state=[REDACTED]
print(redact_request_url("ticket=eyJ&page=2"))  # ticket=[REDACTED]&page=2
print(redact_request_url("country_code=BR"))  # country_code=BR

print(redact_request_url("invite_key=abc"))  # invite_key=abc
register_credential_query_keys("invite_key")
print(redact_request_url("invite_key=abc"))  # invite_key=[REDACTED]
```

O nome é comparado inteiro, por isso `country_code` fica. Um parâmetro seu que
carrega credencial entra uma vez, com `register_credential_query_keys`, e passa
a valer no processo inteiro.

## Ligar o Sentry: `init_sentry`

`init_sentry` chama o `sentry_sdk.init` do mesmo jeito na API e em cada worker,
com a redação acima já instalada. O `sentry-sdk` vem no extra `[sentry]`, e só
é importado quando há DSN.

```python
from dataclasses import dataclass

from tempest_common.redaction import init_sentry


@dataclass(frozen=True)
class Settings:
    SENTRY_DSN: str = ""
    SENTRY_ENVIRONMENT: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float | None = None
    SENTRY_PROFILES_SAMPLE_RATE: float | None = None

    @property
    def sentry_configured(self) -> bool:
        return bool(self.SENTRY_DSN)


print(init_sentry(Settings(), component="worker"))  # False
```

Sem DSN, ela não faz nada e devolve `False`. Com DSN, devolve `True` e:

- instala o `before_send` e os ganchos de trace e de log, então a URL de um
  span também sai sem a credencial;
- transforma registro de log `ERROR` em evento. O `sentry-sdk` 3.x não faz isso
  sozinho, e é assim que a falha de um worker aparece;
- marca todo evento com a tag `component` (`api` ou `worker`);
- num processo que já tem um cliente ativo, não muda nada e devolve `False`.

As settings só precisam dos cinco nomes do exemplo (`SentrySettingsLike`); a
`SentrySettings` do `tempest-fastapi-sdk` tem essa forma. O que você passar a
mais (`release=`, `traces_sampler=`...) vai para o `sentry_sdk.init`.

!!! note "`component=\"api\"` precisa do FastAPI"
    Ele liga as integrações do Starlette e do FastAPI. Sem os dois instalados,
    o `sentry-sdk` levanta `DidNotEnable`.

## Exceção sem o valor recusado

O texto de um `ValidationError` imprime `input_value=...`. Num cadastro
inválido, isso é a senha em texto puro, e ela vai para o log **duas vezes**: na
mensagem e na última linha do traceback.

`describe_exception` dá o texto da mensagem, e `safe_exc_info`, a exceção para
o `exc_info=`:

```python
import traceback

from pydantic import Field, ValidationError

from tempest_common.redaction import describe_exception, safe_exc_info
from tempest_common.schemas import BaseSchema


class SignupSchema(BaseSchema):
    email: str
    password: str = Field(min_length=8)


payload: dict[str, str] = {"email": "ana@example.com", "password": "hunter2"}
try:
    SignupSchema.model_validate(payload)
except ValidationError as error:
    print("hunter2" in str(error))  # True
    print(describe_exception(error))  # pydantic_core._pydantic_core.ValidationError: SignupSchema: 1 validation error; password: String should have at least 8 characters [string_too_short]
    safe: str = "".join(traceback.format_exception(safe_exc_info(error)))
    print("hunter2" in safe)  # False
    print("model_validate" in safe)  # True
```

- O resumo tem o modelo, o campo, a mensagem e o tipo do erro. `input` e `ctx`
  ficam de fora.
- `safe_exc_info` mantém **os frames** e troca só o texto. Vale também quando o
  `ValidationError` está em `__cause__`, em `__context__` ou num
  `ExceptionGroup`, e quando a exceção de fora copiou o texto dele
  (`f"falhou: {exc}"`).
- Exceção que não carrega dado volta **a mesma**, com mensagem e traceback
  completos.

No [`LogUtils`](logging.md), os dois entram assim:

```python
import json
import tempfile
from pathlib import Path

from pydantic import Field, ValidationError

from tempest_common.logging import LogUtils
from tempest_common.redaction import describe_exception, safe_exc_info
from tempest_common.schemas import BaseSchema


class SignupSchema(BaseSchema):
    password: str = Field(min_length=8)


payload: dict[str, str] = {"password": "hunter2"}
with tempfile.TemporaryDirectory() as tmp:
    log = LogUtils("signup", log_dir=tmp, stdout=False, scope="logger")
    try:
        SignupSchema.model_validate(payload)
    except ValidationError as error:
        log.error(
            "cadastro recusado: %s",
            describe_exception(error),
            exc_info=safe_exc_info(error),
        )

    line = json.loads((Path(tmp) / "error.log").read_text().splitlines()[0])
    print("hunter2" in line["message"] + line["exception"])  # False

    for handler in list(log.logger.handlers):
        log.logger.removeHandler(handler)
        handler.close()
```

!!! note "A mensagem do seu validador"
    `raise ValueError(f"{value} é fraca")` devolve a senha dentro da mensagem.
    Quando a mensagem de um validador repete um valor da entrada, ela sai como
    `message withheld: it repeats the input`. Valor com menos de
    quatro letras ou números só conta quando aparece sozinho: `1` não é
    achado dentro de `10`. Nome de campo (`start`) não conta como valor.
    Mensagem que mostra **um pedaço** do valor não é reconhecida: não ponha o
    valor na mensagem.

### Declarar outros tipos

Só o `ValidationError` do Pydantic vem registrado. Se outra biblioteca sua cita
o dado que recusou (um driver de banco, por exemplo), registre o tipo uma vez,
no import:

```python
from tempest_common.redaction import (
    describe_exception,
    register_exception_describer,
    safe_exc_info,
)


class DriverError(Exception):
    """Quotes the row it refused."""


def describe_driver_error(error: DriverError) -> str:
    return "unique violation; row withheld"


print(describe_exception(DriverError("Key (cpf)=(123) already exists")))  # DriverError: Key (cpf)=(123) already exists

register_exception_describer(DriverError, describe_driver_error)
error: DriverError = DriverError("Key (cpf)=(123) already exists")
print(describe_exception(error))  # DriverError: unique violation; row withheld
print(safe_exc_info(error))  # DriverError: unique violation; row withheld
```

O registro vale para o processo inteiro e para as subclasses. Da cadeia, o que
está **abaixo** de um tipo registrado é descartado, porque repete o mesmo dado.

## Credencial na URL de uma linha de log

O log de um cliente HTTP costuma citar a URL inteira. A política padrão esconde
o valor de `?ticket=` (o que abre um stream SSE) e de `?key=` (chave de API na
query):

```python
from tempest_common.redaction import RedactionPolicy

policy: RedactionPolicy = RedactionPolicy()
print(policy.redact_text("GET /geocode?key=abc&q=rua"))  # GET /geocode?key=[REDACTED]&q=rua
print(policy.redact_text("cache miss, key=user:42"))  # cache miss, key=user:42
```

Só vale como parâmetro de URL, depois de `?` ou `&`: `key=` solto no texto,
`ticket_id=` e `monkey=` ficam como estão. O nome que você passa a
`register_credential_query_keys` entra junto. `code` e `state` ficam de fora,
porque um log também cita URL com `code` de erro; para escondê-los, use
`extra_patterns=[CREDENTIAL_QUERY_PATTERN]`.

## Recapitulando

- `RedactionPolicy`: chave sensível pelo nome, valor sensível pelo formato.
- `RedactionFilter` vai no **handler**.
- `make_sentry_before_send()` cobre o que o `EventScrubber` não vê.
- `redact_request_url` no path e na query de um request;
  `register_credential_query_keys` para o seu parâmetro.
- `init_sentry` liga o Sentry na API e nos workers, com a redação instalada.
- `describe_exception` e `safe_exc_info`: a exceção no log sem o valor
  recusado; `register_exception_describer` ensina outros tipos.
- O `tempest-fastapi-sdk` reexporta estes mesmos objetos em
  `tempest_fastapi_sdk.core`.
