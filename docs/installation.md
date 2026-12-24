---
description: "Como instalar o tempest-common com uv ou pip, o que vem na base e o que os extras [image], [totp], [password], [jwt], [oauth], [redis], [s3], [storage-encryption], [pdf*], [spreadsheet] e [webpush] acrescentam."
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

## Os extras `[password]` e `[jwt]`

`tempest_common.security.PasswordUtils` usa o `bcrypt` (extra `[password]`)
e `tempest_common.security.JWTUtils` usa o PyJWT (extra `[jwt]`), com os
mesmos pisos do extra `[auth]` do `tempest-fastapi-sdk`:

```bash
uv add "tempest-common[password,jwt]"
```

Sem eles, `import tempest_common.security` funciona; instanciar a classe
levanta `ImportError` com o nome do extra.

## O extra `[oauth]`

`tempest_common.security.oauth.OIDCTokenVerifier` usa o PyJWT com o
`cryptography`, que confere a assinatura RS256 do realm, com os mesmos pisos
do extra `[oidc]` do `tempest-fastapi-sdk`:

```bash
uv add "tempest-common[oauth]"
```

Os clients do Google, do GitHub e o `OIDCProvider` não pedem extra.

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

O `[storage-encryption]` também serve o `RSAWebhookSignatureVerifier`
([webhooks](webhooks.md)).

## Conferindo

```python
import tempest_common
from tempest_common.text import FuzzyIndex

print(tempest_common.__version__)
index: FuzzyIndex[int] = FuzzyIndex([("São Paulo", 1)])
print(index.search("sao paolo")[0].value)  # 1
```

## O extra `[webpush]`

`tempest_common.webpush.WebPushDispatcher` usa o `pywebpush`, importado no
primeiro envio, com o mesmo piso do extra `[webpush]` do
`tempest-fastapi-sdk`:

```bash
uv add "tempest-common[webpush]"
```

## Recapitulando

- `uv add tempest-common` instala a base (`pydantic` + `httpx`).
- `[image]` acrescenta o Pillow para `decode_image`.
- `[totp]` acrescenta o `pyotp` e o `segno` para o TOTP.
- `[password]` acrescenta o `bcrypt`, e `[jwt]` o PyJWT.
- `[oauth]` acrescenta o PyJWT e o `cryptography` para o `OIDCTokenVerifier`.
- `[webpush]` acrescenta o `pywebpush` e o `cryptography` para o `WebPushDispatcher`.
- `[redis]` acrescenta o `redis` para `tempest_common.cache`.
- `[s3]` e `[storage-encryption]` acrescentam o `minio` e o `cryptography` para `tempest_common.storage`.
- `[pdf]`, `[pdf-read]` e `[pdf-layout]` acrescentam WeasyPrint/Jinja2/segno, `pypdf` e `pdfplumber` para `tempest_common.pdf`; `[spreadsheet]`, o `openpyxl`.
