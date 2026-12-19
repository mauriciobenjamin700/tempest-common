---
description: "load_lazy_attribute: o __getattr__ da PEP 562 que faz um __init__ reexportar nomes sem importar os submódulos pesados antes da hora."
---

# Reexportação lazy

Um `__init__.py` que reexporta tudo com `from .pesado import X as X` cobra
o preço de todos os submódulos no `import pacote`, inclusive daqueles cuja
dependência opcional nem está instalada. A saída da PEP 562 é um
`__getattr__` de módulo: o nome só é importado quando alguém o lê.

`load_lazy_attribute` é esse `__getattr__` pronto. O `__init__` guarda um
mapa (nome exportado → módulo que o define) e delega:

```python
import importlib
import sys
import tempfile
from pathlib import Path

INIT: str = '''
from typing import TYPE_CHECKING

from tempest_common.lazy import load_lazy_attribute

if TYPE_CHECKING:
    from shop.reports import build_report as build_report

_ATTRIBUTES: dict[str, str] = {"build_report": "shop.reports"}

__all__: list[str] = ["build_report"]

if not TYPE_CHECKING:

    def __getattr__(name: str) -> object:
        return load_lazy_attribute(__name__, name, _ATTRIBUTES, globals())
'''

REPORTS: str = '''
def build_report(total: int) -> str:
    return f"total={total}"
'''

root = Path(tempfile.mkdtemp()) / "shop"
root.mkdir()
(root / "__init__.py").write_text(INIT, encoding="utf-8")
(root / "reports.py").write_text(REPORTS, encoding="utf-8")
sys.path.insert(0, str(root.parent))

shop = importlib.import_module("shop")
print("shop.reports" in sys.modules)  # False
print(shop.build_report(3))  # total=3
print("shop.reports" in sys.modules)  # True
print("build_report" in vars(shop))  # True
```

O `import shop` não carregou `shop.reports`; a primeira leitura de
`shop.build_report` carregou, e guardou o nome no `globals()` do pacote. Da
segunda vez em diante é uma leitura comum, sem passar pelo hook.

## As três respostas

- **Nome do mapa:** importa o módulo que o define, devolve o objeto e o
  guarda no `namespace`.
- **Submódulo fora do mapa:** devolve o submódulo (`shop.reports`), como os
  imports eager deixavam acessível. Não guarda.
- **Qualquer outra coisa:** `AttributeError`, com a mesma mensagem do
  Python (`module 'shop' has no attribute 'x'`).

!!! tip "Por que o `if not TYPE_CHECKING`"
    Um `__getattr__` visível para o type checker faz ele tipar **todo**
    atributo desconhecido como o retorno do hook: um erro de digitação do
    consumidor (`shop.buld_report`) deixa de ser erro. Os imports sob
    `TYPE_CHECKING` dão o tipo real de cada nome, e o hook fica escondido.

## Recapitulando

- O mapa, os imports sob `TYPE_CHECKING` e o `__all__` listam os mesmos
  nomes.
- `load_lazy_attribute(__name__, name, _ATTRIBUTES, globals())` é o corpo
  inteiro do `__getattr__`.
- O módulo só importa a biblioteca padrão: roda antes de qualquer
  dependência opcional.
