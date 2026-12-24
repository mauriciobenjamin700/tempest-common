---
description: "Como instalar o tempest-common com uv ou pip, o que vem na base e o que os extras [image], [totp], [password], [jwt], [redis], [s3], [storage-encryption], [email], [pdf*] e [spreadsheet] acrescentam."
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

`tempest_common.images` (`decode_image`, `strip_image_metadata`) usa o
Pillow. Ele fica fora da base:

```bash
uv add "tempest-common[image]"
```

Sem o extra, `import tempest_common.images` funciona; o Pillow só é
importado na primeira chamada de uma das duas funções.

## O extra `[totp]`

`tempest_common.security.TOTPHelper` usa o `pyotp`, e o QR code de
provisionamento usa o `segno`. Os dois ficam fora da base:

```bash
uv add "tempest-common[totp]"
```

Sem o extra, `import tempest_common.security` funciona; cada um só é
importado na primeira chamada que precisa dele.

## Os extras `[password]` e `[jwt]`

`tempest_common.security.PasswordUtils` usa o `bcrypt` (extra `[password]`)
e `tempest_common.security.JWTUtils` usa o PyJWT (extra `[jwt]`), com os
mesmos pisos do extra `[auth]` do `tempest-fastapi-sdk`:

```bash
uv add "tempest-common[password,jwt]"
```

Sem eles, `import tempest_common.security` funciona; instanciar a classe
levanta `ImportError` com o nome do extra.

## O extra `[redis]`

`tempest_common.cache.AsyncRedisManager` usa o `redis` (`redis.asyncio`),
com o mesmo piso do extra `[cache]` do `tempest-fastapi-sdk`:

```bash
uv add "tempest-common[redis]"
```

Sem o extra, `import tempest_common.cache` funciona; `connect()` levanta
`ImportError` com o nome dos extras `tempest-common[redis]` e
`tempest-fastapi-sdk[cache]`.

## Os extras `[pdf]`, `[pdf-read]`, `[pdf-layout]` e `[spreadsheet]`

`tempest_common.pdf` e `tempest_common.spreadsheet` são *lazy* e separam
cada biblioteca opcional no próprio extra, com os mesmos pisos do
`tempest-fastapi-sdk`:

```bash
uv add "tempest-common[pdf]"         # weasyprint, jinja2, segno
uv add "tempest-common[pdf-read]"    # pypdf
uv add "tempest-common[pdf-layout]"  # pdfplumber
uv add "tempest-common[spreadsheet]" # openpyxl
```

O `weasyprint` exige também Pango e fontconfig do sistema operacional; o
caminho CSV de Google Sheets (`read_google_sheet`, `read_google_sheet_as`)
e todos os schemas/formatadores funcionam na base.

## O extra `[email]`

`tempest_common.email.EmailUtils` importa o `aiosmtplib` ao ser instanciado e
o Jinja2 no primeiro `render_template`, com os mesmos pisos do extra `[email]`
do `tempest-fastapi-sdk`:

```bash
uv add "tempest-common[email]"
```

Sem o extra, `import tempest_common.email` funciona; `EmailUtils(...)` levanta
`ImportError` citando `tempest-common[email]`.

## Os extras `[s3]` e `[storage-encryption]`

`tempest_common.storage` importa o `minio` ao instanciar `AsyncS3Client`, e o
`cryptography` ao instanciar `LocalObjectCipher`, com os mesmos pisos dos
extras do `tempest-fastapi-sdk`:

```bash
uv add "tempest-common[s3]"                  # minio
uv add "tempest-common[storage-encryption]"  # cryptography
```

Sem o extra, `import tempest_common.storage` funciona; `AsyncS3Client(...)`
levanta `ImportError` citando `tempest-common[s3]`.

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
- `[image]` acrescenta o Pillow para `tempest_common.images`.
- `[email]` acrescenta o `aiosmtplib` e o Jinja2 para `tempest_common.email`.
- `[totp]` acrescenta o `pyotp` e o `segno` para o TOTP.
- `[password]` acrescenta o `bcrypt`, e `[jwt]` o PyJWT.
- `[redis]` acrescenta o `redis` para `tempest_common.cache`.
- `[s3]` e `[storage-encryption]` acrescentam o `minio` e o `cryptography` para `tempest_common.storage`.
- `[pdf]`, `[pdf-read]` e `[pdf-layout]` acrescentam WeasyPrint/Jinja2/segno, `pypdf` e `pdfplumber` para `tempest_common.pdf`; `[spreadsheet]`, o `openpyxl`.
