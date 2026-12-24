---
description: "sniff_mime, sniff_audio, guess_media_type e ImageMediaTypeEnum: descobrir o que um arquivo é pelos bytes e pelo nome, sem depender do host."
---

# Tipos de mídia

O `Content-Type` de um upload é o cliente quem escreve. Um HTML com
`<script>` enviado como `image/jpeg` passa por qualquer checagem que só lê o
cabeçalho. E o caminho inverso também falha: `mimetypes.guess_type` responde
`.xlsx` numa máquina de desenvolvimento e `None` dentro de uma imagem
`python:3.13-slim`, que não traz `/etc/mime.types`.

`tempest_common.media` resolve as duas pontas sem framework:

- `sniff_mime` lê os primeiros bytes e diz o que o arquivo **é**;
- `sniff_audio` faz o mesmo para áudio;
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

## Áudio: `sniff_audio`

O endpoint que recebe recado de voz usa `sniff_audio`, e compara com o tipo
declarado depois de passá-lo por `canonical_audio_mime`:

```python
from tempest_common.media import canonical_audio_mime, sniff_audio, sniff_mime

voice: bytes = bytes.fromhex(
    "1a45dfa39f4286810142f7810142f2810442f381084282847765626d42878104"
)
print(sniff_audio(voice))  # audio/webm
print(canonical_audio_mime("audio/webm;codecs=opus"))  # audio/webm
print(sniff_audio(b"<!DOCTYPE html>"))  # None
print(sniff_mime(voice))  # None
```

`SNIFFABLE_AUDIO_MIMETYPES` lista as respostas: `audio/wav`, `audio/ogg`,
`audio/webm`, `audio/mp4` (M4A incluído), `audio/mpeg`, `audio/aac` (ADTS),
`audio/amr` e `audio/amr-wb`. `canonical_audio_mime` resolve os apelidos que
navegador e celular mandam, como `audio/x-m4a`, `audio/mp3` e
`audio/x-wav`.

- **É opt-in.** `sniff_mime` continua respondendo `None` para áudio: um
  upload que passa hoje continua passando.
- **Confere o contêiner, não as trilhas.** Ogg, WebM e MP4 também carregam
  vídeo, e um vídeo num deles responde o mesmo `audio/*`.
- **Leia 8200 bytes.** MP3 e ADTS não têm número mágico, só um cabeçalho
  curto; quando o trecho alcança o segundo quadro, ele também é conferido.
  Com menos bytes, um arquivo aleatório pode casar.
Quem recusa um arquivo pelo tipo levanta `InvalidFileTypeError` (`415`,
`INVALID_FILE_TYPE`), daqui mesmo: é o que o `UploadStorage` de
[storage](storage.md) e o `strip_image_metadata` de [imagens](images.md)
usam.

## Recapitulando

- Confie nos bytes (`sniff_mime`, `ImageMediaTypeEnum.matches`), não no
  `Content-Type`.
- Para áudio, `sniff_audio(bytes) == canonical_audio_mime(declarado)`.
- `guess_media_type` dá a mesma resposta no notebook e no container slim.
- Só biblioteca padrão e Pydantic, nenhum framework.
