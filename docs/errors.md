---
description: "ValidationValueError: o ValueError com código estável que os validadores BR levantam, para traduzir a mensagem pelo código e não pela frase."
---

# Erros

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

## Exemplo completo: traduzir pelo código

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

## Atributos

| Atributo | Tipo | O que é |
| --- | --- | --- |
| `code` | `str` | chave do catálogo, em `UPPER_SNAKE`, o que a separa dos tipos de erro do Pydantic (`lower_snake`) |
| `params` | `dict[str, Any]` | valores para a mensagem traduzida; sempre um `dict`, vazio por padrão |

## Recapitulando

- Levante `ValidationValueError(code, frase, params=...)` no seu validador.
- Leia `code` e `params` de `ctx["error"]` para traduzir.
- Continua sendo `ValueError`: todo `except ValueError` existente pega.
