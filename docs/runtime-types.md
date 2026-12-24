---
description: "strict_types, typed e require_annotations: os tipos anotados numa função conferidos a cada chamada, nas bordas onde o dado vem de fora."
---

# Tipagem em runtime

A anotação de tipo é conferida pelo mypy e **some** quando o código roda.
Numa mensagem de fila, na resposta de uma API ou no argumento de uma linha de
comando, nada impede que um `str` chegue onde você escreveu `int`.

Três decoradores de `tempest_common.utils` conferem de verdade. Eles usam o
`validate_call` do Pydantic, que já é dependência da base.

## Exemplo completo

```python
from pydantic import ValidationError

from tempest_common.utils import strict_types, typed


@strict_types
def add(a: int, b: int) -> int:
    return a + b


@typed
def add_loose(a: int, b: int) -> int:
    return a + b


print(add(1, 2))  # 3

converted: int = add_loose("1", 2)  # type: ignore[arg-type]
print(converted)  # 3

try:
    add("1", 2)  # type: ignore[arg-type]
except ValidationError as error:
    print(error.errors()[0]["type"])  # int_type
```

- `strict_types` recusa o que **já não é** do tipo anotado: `"1"` não vira `1`.
- O `# type: ignore` está ali porque o mypy já recusa a chamada. O dado que
  vem de fora não passa pelo mypy, e é para ele que os decoradores servem.
- `typed` converte quando não há ambiguidade: `"1"` vira `1` e a soma dá `3`.
- Os dois conferem os argumentos **e** o retorno.

## Exigir a anotação

`require_annotations` não confere valores. Ele falha **no import** se a função
tiver parâmetro ou retorno sem anotação:

```python
from tempest_common.utils import require_annotations


def total(price, quantity: int) -> int:  # type: ignore[no-untyped-def]
    return int(price) * quantity


try:
    require_annotations(total)
except TypeError as error:
    print(error)  # total: missing type annotation for parameter 'price'
```

`self`, `cls`, `*args` e `**kwargs` ficam de fora.

!!! tip "Só nas bordas"
    Conferir custa tempo a cada chamada. Use onde o dado entra (fila, API
    externa, linha de comando), não em função interna. O corpo de uma
    requisição já foi validado pelo schema.

## Recapitulando

- `strict_types`: confere sem converter.
- `typed`: confere e converte quando é seguro.
- `require_annotations`: exige que a função esteja anotada.
