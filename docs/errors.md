---
description: "TempestError e as categorias 4xx sem framework, make_error com registro por categoria e por classe, e o ValidationValueError com código estável."
---

# Erros

Código que não pode importar framework (este pacote, o `tempest-agents`, um
módulo seu que roda em FastAPI e em Django) ainda precisa recusar entrada,
dizer que algo não existe ou que o chamador não pode. Levantar
`fastapi.HTTPException` amarra esse código ao FastAPI. Levantar `ValueError`
perde o status e o `code`.

`tempest_common.errors` resolve as duas pontas:

- uma família de erros **sem framework**, com `message`, `code` e `details`;
- um **ponto de tradução** por processo: a camada web registra a classe dela
  uma vez e passa a receber a própria exceção, com o mesmo `4xx`.

## As categorias

| Classe | `ErrorKindEnum` | `status_code` | `code` padrão |
| --- | --- | --- | --- |
| `InvalidInputError` | `INVALID_INPUT` | 422 | `VALIDATION_ERROR` |
| `UnauthorizedError` | `UNAUTHORIZED` | 401 | `UNAUTHORIZED` |
| `ForbiddenError` | `FORBIDDEN` | 403 | `FORBIDDEN` |
| `NotFoundError` | `NOT_FOUND` | 404 | `NOT_FOUND` |
| `ConflictError` | `CONFLICT` | 409 | `CONFLICT` |
| `PayloadTooLargeError` | `PAYLOAD_TOO_LARGE` | 413 | `FILE_TOO_LARGE` |
| `TooManyRequestsError` | `TOO_MANY_REQUESTS` | 429 | `TOO_MANY_REQUESTS` |

Todas herdam de `TempestError`, que herda de `Exception` e de mais nada. Os
`code` são os mesmos das exceções do `tempest-fastapi-sdk`
(`ValidationException`, `NotFoundException`...), e o catálogo de
[mensagens](i18n.md) traduz cada um.

## Exemplo completo: levantar e capturar sem framework

```python
from tempest_common.errors import (
    InvalidInputError,
    TempestError,
    make_error,
)


class PasswordTooLongError(InvalidInputError):
    code: str = "PASSWORD_TOO_LONG"
    message: str = "Password is too long"


def check_password(password: str) -> None:
    if len(password.encode()) > 72:
        raise make_error(PasswordTooLongError, details={"max_bytes": 72})


def answer(password: str) -> tuple[int, dict[str, object]]:
    try:
        check_password(password)
    except TempestError as exc:
        return exc.status_code, {"code": exc.code, "details": exc.details}
    return 200, {}


print(answer("x" * 100))  # (422, {'code': 'PASSWORD_TOO_LONG', 'details': {'max_bytes': 72}})
print(answer("curta"))  # (200, {})
```

O que aconteceu:

1. `PasswordTooLongError` é uma classe específica: herda a categoria (`422`)
   de `InvalidInputError` e declara o próprio `code`.
2. `make_error(PasswordTooLongError, ...)` montou a exceção. Sem nada
   registrado, é a própria `PasswordTooLongError`, com `message` e `code`
   padrão da classe.
3. `answer` é o formato de uma view Django: captura `TempestError` e responde
   com `status_code`, `code` e `details`.

!!! tip "Por que `raise make_error(...)` e não `raise PasswordTooLongError(...)`"
    O `raise` direto funciona, mas só levanta a classe daqui. `make_error`
    consulta o registro e deixa a camada web trocar a classe pela dela. Quem
    levanta é sempre o chamador (`raise make_error(...) from exc`), então o
    encadeamento e o fluxo de controle do type checker continuam no lugar.

## Exemplo completo: a camada web registra a classe dela

A camada web declara uma classe que herda **das duas**: a exceção do
framework primeiro, a classe daqui depois. Registra uma vez, no import. A
classe `FakeHTTPException` abaixo faz o papel do `HTTPException` do FastAPI,
para o exemplo rodar sem ele.

```python
from typing import Any

from tempest_common.errors import (
    ErrorKindEnum,
    InvalidInputError,
    NotFoundError,
    make_error,
    register_error_class,
)


class FakeHTTPException(Exception):
    def __init__(self, status_code: int, detail: str | None = None) -> None:
        self.status_code = status_code
        self.detail = detail


class AppException(FakeHTTPException):
    status_code: int = 500
    message: str = "Internal server error"
    code: str = "INTERNAL_SERVER_ERROR"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code if code is not None else type(self).code
        self.details: dict[str, Any] = details or {}
        self.message = message if message is not None else type(self).message
        super().__init__(type(self).status_code, self.message)


class PasswordTooLongError(InvalidInputError):
    code: str = "PASSWORD_TOO_LONG"


class PasswordTooLongException(AppException, PasswordTooLongError):
    status_code: int = 422
    code: str = "PASSWORD_TOO_LONG"


class NotFoundException(AppException, NotFoundError):
    status_code: int = 404
    code: str = "NOT_FOUND"


register_error_class(PasswordTooLongError, PasswordTooLongException)
register_error_class(NotFoundError, NotFoundException)

try:
    raise make_error(PasswordTooLongError, details={"max_bytes": 72})
except PasswordTooLongError as exc:
    print(type(exc).__name__, isinstance(exc, FakeHTTPException))  # PasswordTooLongException True
    print(exc.status_code, exc.code, exc.details)  # 422 PASSWORD_TOO_LONG {'max_bytes': 72}

error = make_error(ErrorKindEnum.NOT_FOUND, "voice not found")
print(type(error).__name__)  # NotFoundException
```

O que aconteceu:

1. `PasswordTooLongException` é ao mesmo tempo a exceção do framework e uma
   `PasswordTooLongError`. O MRO lineariza sem conflito: a família do
   framework primeiro, a daqui depois, `Exception` no fim.
2. `register_error_class` exige que a substituta seja **subclasse** da
   classe registrada. É isso que garante que o `except PasswordTooLongError`
   escrito sem framework continua pegando.
3. `make_error` passou o `code` da classe daqui. Mesmo uma substituta que
   esquece de declarar `code` (e herdaria `VALIDATION_ERROR` do lado do
   framework) responde `PASSWORD_TOO_LONG`.
4. Registrar a classe de uma **categoria** (`NotFoundError`) também serve
   `make_error(ErrorKindEnum.NOT_FOUND, ...)`.

!!! warning "Uma classe específica não cai na categoria"
    Com só `InvalidInputError` registrada, `make_error(PasswordTooLongError)`
    devolve a `PasswordTooLongError` daqui, não a substituta da categoria:
    a substituta não é uma `PasswordTooLongError`, e o `except` do código sem
    framework deixaria de pegar. Registre cada classe específica.

## Registro por categoria

`register_error_factory(kind, factory)` é o mecanismo que o `tempest-agents`
publicou primeiro, com a mesma assinatura. A fábrica é qualquer callable
`(message, /, *, code, details) -> BaseException`, e recebe `code=None`
quando quem levantou não passou um. A ordem de busca de
`make_error(kind, ...)` é: a fábrica do kind, depois a classe registrada para
a categoria (`DEFAULT_ERRORS[kind]`), depois a própria categoria.

!!! info "Estado do processo"
    Os dois registros são variáveis de módulo, um por processo, e o
    `tempest-fastapi-sdk` e o `tempest-agents` usam estes mesmos objetos.
    Registre no import ou na inicialização, nunca por requisição. As duas
    funções de registro devolvem o que substituíram, para um teste restaurar.

## `ValidationValueError`

O Pydantic arquiva tudo que um validador de campo levanta sob um tipo só,
`value_error`, com a exceção original em `ctx["error"]`. Para quem traduz
mensagem por tipo, `invalid CPF/CNPJ`, `invalid CEP` e o `ValueError` do seu
próprio validador viram a mesma coisa, e o único jeito de separar seria
comparar a frase em inglês. Esse acoplamento quebra calado no dia em que a
frase muda.

`ValidationValueError` resolve isso: é um `ValueError` com um `code`
estável (`INVALID_CPF`, `INVALID_UF`, `UNKNOWN_CITY`...) e `params` para
interpolar na mensagem. Todo validador de [`tempest_common.br`](br.md)
levanta ele.

### Exemplo completo: traduzir pelo código

```python
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ValidationError

from tempest_common.br import CPFField
from tempest_common.errors import ValidationValueError

CATALOG: dict[str, str] = {
    "INVALID_CPF": "CPF inválido",
    "TOO_YOUNG": "Idade mínima: {minimum} anos",
}


def at_least_18(age: int) -> int:
    if age < 18:
        raise ValidationValueError("TOO_YOUNG", "too young", params={"minimum": 18})
    return age


class SignupSchema(BaseModel):
    cpf: CPFField
    age: Annotated[int, AfterValidator(at_least_18)]


def messages(exc: ValidationError) -> list[str]:
    found: list[str] = []
    for error in exc.errors():
        inner = error.get("ctx", {}).get("error")
        if isinstance(inner, ValidationValueError) and inner.code in CATALOG:
            found.append(CATALOG[inner.code].format(**inner.params))
        else:
            found.append(error["msg"])
    return found


try:
    SignupSchema.model_validate({"cpf": "123", "age": 16})
except ValidationError as exc:
    print(messages(exc))  # ['CPF inválido', 'Idade mínima: 18 anos']
    print(exc.errors()[1]["msg"])  # Value error, too young
```

O que aconteceu:

1. `CPFField` levantou `ValidationValueError("INVALID_CPF", ...)`.
2. O validador próprio `at_least_18` levantou a mesma classe, com `params`.
3. `messages` leu `ctx["error"]`, achou o `code` no catálogo e formatou com
   os `params`. Erro sem código conhecido cai no `msg` do Pydantic.
4. `str(exc)` continua sendo a frase em inglês, então o `msg` do Pydantic
   não muda para quem não lê o código.

!!! tip "Num projeto Django"
    `messages` é o formato de um handler de validação: troque o `CATALOG`
    pelo `gettext` do seu projeto e chame-o onde o `ValidationError` do
    Pydantic é tratado. O `tempest-fastapi-sdk` já faz isso no handler dele,
    resolvendo `VALIDATION.<code>` no catálogo de mensagens.

### Atributos

| Atributo | Tipo | O que é |
| --- | --- | --- |
| `code` | `str` | chave do catálogo, em `UPPER_SNAKE`, o que a separa dos tipos de erro do Pydantic (`lower_snake`) |
| `params` | `dict[str, Any]` | valores para a mensagem traduzida; sempre um `dict`, vazio por padrão |

## Recapitulando

- Levante com `raise make_error(Classe, ...)` ou `make_error(ErrorKindEnum.X, ...)`.
- Sem framework, capture `TempestError` (ou a classe específica) e responda
  com `status_code`, `code` e `details`.
- Numa camada web, declare `class X(SuaExcecao, ClasseDaqui)` e registre com
  `register_error_class` uma vez por processo.
- Levante `ValidationValueError(code, frase, params=...)` no seu validador.
- Leia `code` e `params` de `ctx["error"]` para traduzir.
- Continua sendo `ValueError`: todo `except ValueError` existente pega.
