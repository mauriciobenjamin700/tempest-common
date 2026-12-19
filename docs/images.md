---
description: "decode_image do extra [image]: decodificar imagem não confiável e recusar arquivo truncado seja qual for o switch global do Pillow."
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

## Recapitulando

- `decode_image(bytes | str | Path)` devolve a imagem já decodificada.
- Arquivo truncado levanta `OSError`, sempre.
