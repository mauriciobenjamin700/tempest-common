---
description: "accepts_keyword: saber se um callable aceita um argumento nomeado antes de passá-lo, para não quebrar override antigo."
---

# Introspecção

Uma biblioteca que chama um método que o consumidor pode sobrescrever não
pode simplesmente começar a passar um argumento novo: o override antigo,
escrito antes do argumento existir, levanta `TypeError` em runtime. O
type-checker não vê, porque o override mora no código do consumidor.

`accepts_keyword` lê a assinatura e responde se o argumento pode ser passado
por nome.

## Exemplo completo

```python
from tempest_common.introspection import accepts_keyword


class Notifier:
    def send(self, message: str, *, locale: str = "pt-BR") -> str:
        return f"[{locale}] {message}"


class LegacyNotifier(Notifier):
    def send(self, message: str) -> str:  # type: ignore[override]
        return message


def deliver(notifier: Notifier, message: str) -> str:
    if accepts_keyword(notifier.send, "locale"):
        return notifier.send(message, locale="en-US")
    return notifier.send(message)


print(deliver(Notifier(), "hi"))  # [en-US] hi
print(deliver(LegacyNotifier(), "oi"))  # oi
```

`LegacyNotifier` foi escrito quando `send` ainda não tinha `locale` (o
`# type: ignore[override]` só existe porque o exemplo põe as duas versões no
mesmo arquivo). Sem o `accepts_keyword`, `deliver` levantaria `TypeError`
nele.

## O que conta como aceito

| Parâmetro | `accepts_keyword` |
| --- | --- |
| `def f(locale)` ou `def f(*, locale)` | `True` |
| `def f(**kwargs)` | `True` |
| `def f(locale, /)` (só posicional) | `False` |
| assinatura que o `inspect` não consegue ler | `False` |

## Recapitulando

- Leia a assinatura uma vez e só passe o argumento novo quando ele for
  aceito.
- Só biblioteca padrão, nenhuma dependência.
