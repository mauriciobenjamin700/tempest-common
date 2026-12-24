---
description: "sniff_mime, guess_media_type e ImageMediaTypeEnum: descobrir o que um arquivo é pelos bytes e pelo nome, sem depender do host."
---

# Tipos de mídia

O `Content-Type` de um upload é o cliente quem escreve. Um HTML com
`<script>` enviado como `image/jpeg` passa por qualquer checagem que só lê o
cabeçalho. E o caminho inverso também falha: `mimetypes.guess_type` responde
`.xlsx` numa máquina de desenvolvimento e `None` dentro de uma imagem
`python:3.13-slim`, que não traz `/etc/mime.types`.

`tempest_common.media` resolve as duas pontas sem framework:

- `sniff_mime` lê os primeiros bytes e diz o que o arquivo **é**;
- `guess_media_type` responde pelo nome com uma tabela própria antes do
  `mimetypes`;
- `ImageMediaTypeEnum` é o enum Pydantic dos tipos de imagem que dá para
  conferir pelos bytes.

## Exemplo completo

```python
from tempest_common.media import (
    XLSX_MEDIA_TYPE,
    ImageMediaTypeEnum,
    guess_media_type,
    sniff_mime,
)

png: bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
html: bytes = b"<!DOCTYPE html><script>alert(1)</script>"

print(sniff_mime(png))  # image/png
print(sniff_mime(html))  # None
print(guess_media_type("relatorio.XLSX") == XLSX_MEDIA_TYPE)  # True
print(guess_media_type("a.unknownext"))  # None

declared: ImageMediaTypeEnum = ImageMediaTypeEnum(" Image/JPG ")
print(declared.value, declared.extension)  # image/jpeg jpg
print(declared.matches(png))  # False
print(ImageMediaTypeEnum.PNG.matches(png))  # True
```

O que aconteceu:

1. `sniff_mime(png)` achou a assinatura do PNG; o HTML não tem assinatura
   de formato binário conhecido e voltou `None`.
2. `guess_media_type` achou `.XLSX` na tabela do módulo (a extensão é lida
   sem diferenciar maiúscula) e devolveu `None` para o que ninguém conhece.
3. `ImageMediaTypeEnum(" Image/JPG ")` aparou, baixou a caixa e resolveu o
   apelido `image/jpg` para `image/jpeg`.
4. `matches` compara o tipo declarado com o que os bytes são: o PNG não é
   JPEG.

## O que `sniff_mime` reconhece

`SNIFFABLE_MIMETYPES` lista: JPEG, PNG, GIF, BMP, WebP, HEIC e PDF.

!!! info "`None` não quer dizer inválido"
    `None` significa "não é um dos formatos binários com assinatura". Texto,
    CSV, JSON e a maioria dos formatos de escritório não têm assinatura;
    confira se o tipo declarado está em `SNIFFABLE_MIMETYPES` antes de tratar
    a ausência como contradição.

HEIC é uma caixa `ftyp` do ISO-BMFF. A marca principal em `HEIC_BRANDS` é
HEIC; uma marca neutra (`HEIF_STRUCTURAL_BRANDS`, `mif1`/`msf1`) só é HEIC
quando uma marca compatível da caixa está em `HEIC_BRANDS`. AVIF usa o mesmo
contêiner e volta `None`. Leia pelo menos 32 bytes para cobrir as marcas.

Quem recusa um arquivo pelo tipo levanta `InvalidFileTypeError` (`415`,
`INVALID_FILE_TYPE`), daqui mesmo: é o que o `UploadStorage` de
[storage](storage.md) e o `strip_image_metadata` de [imagens](images.md)
usam.

## Recapitulando

- Confie nos bytes (`sniff_mime`, `ImageMediaTypeEnum.matches`), não no
  `Content-Type`.
- `guess_media_type` dá a mesma resposta no notebook e no container slim.
- Só biblioteca padrão e Pydantic, nenhum framework.
