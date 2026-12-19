---
description: "Como usar o BaseSchema do tempest-common: configuração compartilhada, to_dict, to_json e o cuidado com enums."
---

# Schemas

Todo DTO de um pacote Tempest herda de `BaseSchema`. Ele junta numa classe
a configuração que todo schema repetia à mão.

## Primeiro schema

```python
from tempest_common.schemas import BaseSchema


class UserSchema(BaseSchema):
    name: str
    email: str
    nickname: str | None = None


user: UserSchema = UserSchema(name="  Ana  ", email="ana@example.com", role="admin")
print(user.name)  # Ana
print(user.to_dict())  # {'name': 'Ana', 'email': 'ana@example.com'}
print(user.to_dict(exclude=["email"], include={"id": 1}))  # {'name': 'Ana', 'id': 1}
print(user.to_json())  # {"name":"Ana","email":"ana@example.com","nickname":null}
```

O que aconteceu, linha a linha:

1. `"  Ana  "` virou `"Ana"`: `str_strip_whitespace=True` apara toda string.
2. `role="admin"` sumiu sem erro: `extra="ignore"` descarta campo desconhecido.
3. `to_dict()` deixou `nickname` de fora: ele tira `None` e o que não foi
   passado (`exclude_none` + `exclude_unset`).
4. `exclude` e `include` filtram e acrescentam chaves numa passada só.

## A configuração

| Opção | Valor | Efeito |
| --- | --- | --- |
| `extra` | `"ignore"` | campo desconhecido é descartado |
| `from_attributes` | `True` | aceita objeto de ORM (`model_validate(row)`) |
| `use_enum_values` | `True` | o campo guarda o **valor** do enum |
| `str_strip_whitespace` | `True` | apara toda `str` |
| `validate_assignment` | `True` | revalida na atribuição |
| `arbitrary_types_allowed` | `True` | aceita tipo que o Pydantic não conhece |

!!! warning "Enum em campo de schema"
    Com `use_enum_values=True` o campo guarda o valor, não o membro. Compare
    com `==`/`in` e use enum baseado em `str` (`BaseStrEnum`, `StrEnum`) —
    com `Enum` comum a igualdade com o membro dá `False`. Veja [Enums](enums.md).

## Recapitulando

- Herde de `BaseSchema` em vez de repetir `model_config`.
- `to_dict(exclude=..., include=...)` e `to_json()` serializam.
