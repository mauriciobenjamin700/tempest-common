---
description: "ModelLifecycle: carregar um modelo em memória uma vez, mesmo com várias threads, e soltar sem derrubar chamada em andamento."
---

# Ciclo de vida de modelo

Um modelo grande (pesos de rede neural, um índice) é caro de carregar.
Duas coisas dão errado quando cada classe resolve isso sozinha:

- **Corrida na partida a frio:** três requisições chegam juntas, as três
  veem "não carregado" e as três carregam.
- **Descarregar no meio de uma chamada:** o relógio de ociosidade só anda
  quando a chamada termina, e uma chamada longa parece ociosa.

`ModelLifecycle` resolve as duas num lugar só.

## Exemplo completo

```python
import threading

from tempest_common.lifecycle import ModelLifecycle


class Translator:
    def __init__(self) -> None:
        self.model: dict[str, str] | None = None
        self.builds: int = 0
        self.lifecycle: ModelLifecycle = ModelLifecycle(
            build=self._build,
            release=self._release,
            is_loaded=lambda: self.model is not None,
        )

    def _build(self) -> None:
        self.builds += 1
        self.model = {"hello": "olá"}

    def _release(self) -> None:
        self.model = None

    def translate(self, word: str) -> str:
        with self.lifecycle.use():
            assert self.model is not None
            return self.model.get(word, word)


translator: Translator = Translator()
threads: list[threading.Thread] = [
    threading.Thread(target=translator.translate, args=("hello",)) for _ in range(8)
]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(translator.builds)  # 1
print(translator.lifecycle.unload())  # True
print(translator.model)  # None
```

Oito threads chamaram `translate` ao mesmo tempo e o modelo foi construído
**uma** vez.

## Regras

- `use()` registra a chamada, carrega se preciso e, ao sair, roda um
  descarregamento que estava esperando.
- `unload()` durante uma chamada devolve `False` e fica pendente; o modelo
  sai quando a última chamada termina.
- `unload_if_idle(segundos)` nunca adia: com chamada em andamento, `False`.
- `build`, `release` e `is_loaded` são do dono — o lifecycle só decide
  **quando** chamar.

## Recapitulando

- Envolva cada uso do modelo em `with lifecycle.use():`.
- `load()`, `unload()` e `unload_if_idle()` são seguros entre threads.
