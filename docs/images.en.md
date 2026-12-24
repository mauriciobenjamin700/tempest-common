---
description: "decode_image and strip_image_metadata from the [image] extra: decode an untrusted image, refuse a truncated file and drop GPS and EXIF before storing."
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

## Drop the metadata before storing

A phone photo carries EXIF: GPS position, device model, capture time and
sometimes a thumbnail of the uncropped original. `strip_image_metadata`
returns the same image, in the same format, re-encoded from its pixels alone:

```python
import io

from PIL import Image

from tempest_common.images import ImageTypeMismatchError, strip_image_metadata

photo: io.BytesIO = io.BytesIO()
Image.new("RGB", (40, 20), "teal").save(photo, "JPEG", comment=b"secret")
clean: bytes = strip_image_metadata(photo.getvalue(), "image/jpeg")
print(b"secret" in photo.getvalue(), b"secret" in clean)  # True False
print(Image.open(io.BytesIO(clean)).size)  # (40, 20)

try:
    strip_image_metadata(photo.getvalue(), "image/png")
except ImageTypeMismatchError as error:
    print(error.status_code, error.details)  # 415 {'declared': 'image/png', 'detected': 'image/jpeg'}
```

- The EXIF orientation is applied before it goes away, so a portrait photo
  does not come back lying on its side.
- The pixel ceiling (`max_pixels`, 50 million by default) is checked on the
  header, before decoding: a decompression bomb is refused without being
  expanded.
- Animated GIF and WEBP come back as their first frame; HEIC is refused,
  because Pillow ships no codec for it.
- The function is synchronous and CPU-bound: from async code, call it through
  `asyncio.to_thread`.

| Class | HTTP | `code` | Also a |
| --- | --- | --- | --- |
| `ImageDecodeError` | `422` | `IMAGE_DECODE_FAILED` | `InvalidInputError` |
| `ImageTypeMismatchError` | `415` | `IMAGE_TYPE_MISMATCH` | `InvalidFileTypeError` |
| `ImageFormatUnsupportedError` | `415` | `IMAGE_FORMAT_UNSUPPORTED` | `InvalidFileTypeError` |
| `ImageTooLargeError` | `413` | `IMAGE_TOO_LARGE` | `PayloadTooLargeError` |

## Recap

- `decode_image(bytes | str | Path)` returns the image, already decoded.
- A truncated file raises `OSError`, always.
- `strip_image_metadata(bytes, type)` returns the image without EXIF, XMP,
  IPTC, ICC or comments, and refuses the file instead of returning the
  original.
