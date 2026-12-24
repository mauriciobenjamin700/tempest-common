---
description: "decode_image e strip_image_metadata do extra [image]: decodificar imagem não confiável, recusar arquivo truncado e tirar GPS e EXIF antes de guardar."
---

# Imagens

!!! info "Precisa do extra"
    `uv add "tempest-common[image]"`

`PIL.ImageFile.LOAD_TRUNCATED_IMAGES` é um switch do processo inteiro, e
`import weasyprint` o liga. Com ele ligado, o Pillow completa o fim de um
PNG cortado com cinza e devolve a imagem — e a validação que contava com o
`load()` levantar aceita meio arquivo.

`decode_image` não lê nem escreve o switch. Ela serve os bytes por um
`ImageStream`, que registra se o decodificador pediu bytes depois do fim:
imagem completa nunca pede, imagem truncada sempre pede.

## Exemplo completo

```python
import io

from PIL import Image

from tempest_common.images import TruncatedImageError, decode_image

buffer: io.BytesIO = io.BytesIO()
Image.new("RGB", (64, 64), "teal").save(buffer, format="PNG")
data: bytes = buffer.getvalue()

print(decode_image(data).size)  # (64, 64)
try:
    decode_image(data[: len(data) // 2])
except OSError as error:
    print(type(error).__name__, isinstance(error, TruncatedImageError))
```

Com o switch desligado (o padrão), o Pillow já recusa o arquivo cortado com
o próprio `OSError`. Com o switch ligado, quem recusa é a `decode_image`,
com `TruncatedImageError` — subclasse de `OSError`, então um único
`except OSError` cobre os dois casos.

## Tirar a metadata antes de guardar

A foto do celular leva EXIF: posição de GPS, modelo do aparelho, hora da
captura e às vezes uma miniatura do original sem o recorte.
`strip_image_metadata` devolve a mesma imagem, no mesmo formato, recodificada
só a partir dos pixels:

```python
import io

from PIL import Image

from tempest_common.images import ImageTypeMismatchError, strip_image_metadata

photo: io.BytesIO = io.BytesIO()
Image.new("RGB", (40, 20), "teal").save(photo, "JPEG", comment=b"segredo")
clean: bytes = strip_image_metadata(photo.getvalue(), "image/jpeg")
print(b"segredo" in photo.getvalue(), b"segredo" in clean)  # True False
print(Image.open(io.BytesIO(clean)).size)  # (40, 20)

try:
    strip_image_metadata(photo.getvalue(), "image/png")
except ImageTypeMismatchError as error:
    print(error.status_code, error.details)  # 415 {'declared': 'image/png', 'detected': 'image/jpeg'}
```

- A orientação do EXIF é aplicada antes de sumir, então a foto em pé não
  volta deitada.
- O teto de pixels (`max_pixels`, 50 milhões por padrão) é conferido no
  cabeçalho, antes de decodificar: uma bomba de descompressão é recusada sem
  ser expandida.
- GIF e WEBP animados voltam só com o primeiro quadro; HEIC é recusado,
  porque o Pillow não traz o codec.
- A função é síncrona e usa CPU: de código async, chame por
  `asyncio.to_thread`.

| Classe | HTTP | `code` | Também é |
| --- | --- | --- | --- |
| `ImageDecodeError` | `422` | `IMAGE_DECODE_FAILED` | `InvalidInputError` |
| `ImageTypeMismatchError` | `415` | `IMAGE_TYPE_MISMATCH` | `InvalidFileTypeError` |
| `ImageFormatUnsupportedError` | `415` | `IMAGE_FORMAT_UNSUPPORTED` | `InvalidFileTypeError` |
| `ImageTooLargeError` | `413` | `IMAGE_TOO_LARGE` | `PayloadTooLargeError` |

## Recapitulando

- `decode_image(bytes | str | Path)` devolve a imagem já decodificada.
- Arquivo truncado levanta `OSError`, sempre.
- `strip_image_metadata(bytes, tipo)` devolve a imagem sem EXIF, XMP, IPTC,
  ICC nem comentários, e recusa o arquivo em vez de devolver o original.
