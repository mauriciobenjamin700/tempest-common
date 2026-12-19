---
description: "decode_image from the [image] extra: decode an untrusted image and refuse a truncated file whatever Pillow's global switch says."
---

# Images

!!! info "Needs the extra"
    `uv add "tempest-common[image]"`

`PIL.ImageFile.LOAD_TRUNCATED_IMAGES` is a process-wide switch, and
`import weasyprint` turns it on. With it on, Pillow fills the missing tail
of a cut PNG with gray and returns the image — and validation that relied on
`load()` raising accepts half a file.

`decode_image` neither reads nor writes the switch. It serves the bytes
through an `ImageStream`, which records whether the decoder asked for bytes
past the end: a complete image never does, a truncated one always does.

## Complete example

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

With the switch off (the default), Pillow already refuses the cut file with
its own `OSError`. With the switch on, `decode_image` refuses it, with
`TruncatedImageError` — a subclass of `OSError`, so one `except OSError`
covers both cases.

## Recap

- `decode_image(bytes | str | Path)` returns the image, already decoded.
- A truncated file raises `OSError`, always.
