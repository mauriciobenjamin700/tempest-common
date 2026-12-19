---
description: "Como instalar o tempest-common com uv ou pip, o que vem na base e o que os extras [image] e [totp] acrescentam."
---

# Instalação

Python **3.12 ou mais novo**.

=== "uv"

    ```bash
    uv add tempest-common
    ```

=== "pip"

    ```bash
    pip install tempest-common
    ```

A base traz só duas dependências, sem teto de versão (um teto aqui travaria
o lock de todo projeto que instala o pacote):

| Dependência | Piso |
| --- | --- |
| `pydantic` | `>=2.13.5` |
| `httpx` | `>=0.28.1` |

## O extra `[image]`

`tempest_common.images.decode_image` usa o Pillow. Ele fica fora da base:

```bash
uv add "tempest-common[image]"
```

Sem o extra, `import tempest_common.images` funciona; o Pillow só é
importado na primeira chamada de `decode_image`.

## O extra `[totp]`

`tempest_common.security.TOTPHelper` usa o `pyotp`, e o QR code de
provisionamento usa o `segno`. Os dois ficam fora da base:

```bash
uv add "tempest-common[totp]"
```

Sem o extra, `import tempest_common.security` funciona; cada um só é
importado na primeira chamada que precisa dele.

## Conferindo

```python
import tempest_common
from tempest_common.text import FuzzyIndex

print(tempest_common.__version__)
index: FuzzyIndex[int] = FuzzyIndex([("São Paulo", 1)])
print(index.search("sao paolo")[0].value)  # 1
```

## Recapitulando

- `uv add tempest-common` instala a base (`pydantic` + `httpx`).
- `[image]` acrescenta o Pillow para `decode_image`.
- `[totp]` acrescenta o `pyotp` e o `segno` para o TOTP.
