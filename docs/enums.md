---
description: "BaseStrEnum, BaseIntEnum e LocaleEnum: enums cujo membro é str ou int de verdade, com helpers de introspecção."
---

# Enums

`BaseStrEnum` e `BaseIntEnum` são enums cujos membros **são** `str` e `int`.
Por isso um membro vai direto para uma coluna `String`/`Integer`, para um
JSON ou para uma f-string sem virar `"Classe.MEMBRO"`.

## Exemplo completo

```python
from tempest_common.enums import BaseIntEnum, BaseStrEnum, LocaleEnum, normalize_locale_tag


class OrderStatusEnum(BaseStrEnum):
    PENDING = "pending"
    PAID = "paid"


class PriorityEnum(BaseIntEnum):
    LOW = 1
    HIGH = 2


print(isinstance(OrderStatusEnum.PAID, str))  # True
print(f"status={OrderStatusEnum.PAID}")  # status=paid
print(OrderStatusEnum.values())  # ['pending', 'paid']
print(OrderStatusEnum.choices())  # [('pending', 'PENDING'), ('paid', 'PAID')]
print(OrderStatusEnum.from_value("paid") is OrderStatusEnum.PAID)  # True
print(OrderStatusEnum.from_value("refunded", default=None))  # None
print(f"{PriorityEnum.HIGH:03d}")  # 002
print(normalize_locale_tag("pt_br") is LocaleEnum.PT_BR)  # True
print(normalize_locale_tag("en"))  # en-US
```

## Os helpers

| Método | Devolve |
| --- | --- |
| `values()` | lista dos valores |
| `keys()` | lista dos nomes |
| `choices()` | pares `(valor, nome)` |
| `to_dict()` | `{nome: valor}` |
| `has_value(v)` / `has_key(k)` | `bool` |
| `from_value(v)` | o membro, ou `ValueError` |
| `from_value(v, default=x)` | o membro, ou `x` |

`from_value` é tipado: `OrderStatusEnum.from_value("paid")` é
`OrderStatusEnum` para o mypy, e com `default=None` é `OrderStatusEnum | None`.

## `LocaleEnum`

Uma lista de tags BCP-47 comuns (`LocaleEnum.PT_BR == "pt-BR"`).
`normalize_locale_tag` aceita qualquer caixa, `_` ou `-`, e o subtag
primário sozinho (`"en"` vira `EN_US`).

!!! note "Nome termina em `Enum`"
    Convenção dos pacotes Tempest: `OrderStatusEnum`, não `OrderStatus`.

## Recapitulando

- Membro de `BaseStrEnum` é uma `str`; de `BaseIntEnum`, um `int`.
- `str(membro)` e f-string dão o valor.
- `from_value` com `default` evita `try/except`.
