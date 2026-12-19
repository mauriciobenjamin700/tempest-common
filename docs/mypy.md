---
description: "Plugin do mypy que lê o campo enum de um model com use_enum_values como o valor, pegando o .value que estoura em runtime."
---

# Plugin do mypy

O [`BaseSchema`](schemas.md) liga `use_enum_values=True`: um campo anotado
com um enum guarda o **valor** (`"paid"`), não o membro
(`StatusEnum.PAID`). A anotação continua dizendo o enum, então o mypy aceita
código que o runtime recusa.

## O problema

```text
from tempest_common.enums import BaseStrEnum
from tempest_common.schemas import BaseSchema


class StatusEnum(BaseStrEnum):
    PAID = "paid"


class OrderSchema(BaseSchema):
    status: StatusEnum


def describe(status: StatusEnum) -> str:
    return status.name


order = OrderSchema(status=StatusEnum.PAID)
print(order.status.value)
print(describe(order.status))
```

Só com o plugin do Pydantic, `mypy --strict` responde
`Success: no issues found in 1 source file`. Rodando, a primeira linha
estoura:

```text
AttributeError: 'str' object has no attribute 'value'
```

## Ligar o plugin

No `pyproject.toml`, ao lado do plugin do Pydantic:

```toml
[tool.mypy]
plugins = ["pydantic.mypy", "tempest_common.mypy"]
```

A ordem dos dois não importa: cada um responde a ganchos que o outro não
reivindica. Com o plugin, o mesmo arquivo dá:

```text
probe.py:18: error: "str" has no attribute "value"  [attr-defined]
probe.py:19: error: Argument 1 to "describe" has incompatible type "str"; expected "StatusEnum"  [arg-type]
```

## O que ele muda

Ler o campo dá o tipo do valor: `str` para enum de `str`
(`BaseStrEnum`, `StrEnum`), `int` para enum de `int` (`BaseIntEnum`) e
`object` para um `Enum` puro. `Optional`, união, `list`, `tuple` e `dict`
são reescritos argumento por argumento.

```python
from tempest_common.enums import BaseStrEnum
from tempest_common.schemas import BaseSchema


class StatusEnum(BaseStrEnum):
    PAID = "paid"


class OrderSchema(BaseSchema):
    status: StatusEnum
    history: list[StatusEnum] = []


def label(status: str) -> str:
    return status.upper()


order = OrderSchema(status=StatusEnum.PAID, history=[StatusEnum.PAID])
copy = OrderSchema(status=order.status)
print(label(order.status))  # PAID
print(order.history)  # ['paid']
print(copy.status == StatusEnum.PAID)  # True
```

O construtor continua aceitando o membro e passa a aceitar também o valor:
`OrderSchema(status=order.status)` recebe um `str`, que o Pydantic valida de
volta para o enum.

!!! warning "Só o mypy roda plugin"
    Pyright, Pylance e basedpyright continuam lendo a anotação como está
    escrita. E um construtor chamado por genérico subscrito
    (`Model[T](...)`) não é alargado: converta ali com `StatusEnum(valor)`.

!!! info "Quem usa o `tempest-fastapi-sdk`"
    O SDK expõe este plugin também como `tempest_fastapi_sdk.mypy`. Basta
    um dos dois nomes na lista.

## Recapitulando

- `use_enum_values=True` guarda o valor; sem o plugin, o mypy acredita na
  anotação.
- `plugins = ["pydantic.mypy", "tempest_common.mypy"]`, em qualquer ordem.
- `tempest_common.mypy` importa o `mypy`: é para o mypy carregar, não para o
  seu código importar.
