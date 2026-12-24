---
description: "sniff_mime, guess_media_type and ImageMediaTypeEnum: tell what a file is from its bytes and its name, independent of the host."
---

# Media types

The client writes an upload's `Content-Type`. An HTML page with a `<script>`
sent as `image/jpeg` passes any check that only reads the header. The other
direction fails too: `mimetypes.guess_type` answers `.xlsx` on a developer
machine and `None` inside a `python:3.13-slim` image, which ships no
`/etc/mime.types`.

`tempest_common.media` covers both ends without a framework:

- `sniff_mime` reads the first bytes and says what the file **is**;
- `guess_media_type` answers from the name with its own table before
  `mimetypes`;
- `ImageMediaTypeEnum` is the Pydantic enum of the image types whose bytes
  can be checked.

## Full example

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

What happened:

1. `sniff_mime(png)` found the PNG signature; the HTML carries no known
   binary signature and returned `None`.
2. `guess_media_type` found `.XLSX` in the module's table (the extension is
   read case-insensitively) and returned `None` for what nobody knows.
3. `ImageMediaTypeEnum(" Image/JPG ")` stripped, lowercased and resolved the
   `image/jpg` alias to `image/jpeg`.
4. `matches` checks the declared type against what the bytes are: the PNG is
   not a JPEG.

## What `sniff_mime` recognizes

`SNIFFABLE_MIMETYPES` lists: JPEG, PNG, GIF, BMP, WebP, HEIC and PDF.

!!! info "`None` does not mean invalid"
    `None` means "not one of the binary formats with a signature". Text,
    CSV, JSON and most office formats have none; check whether the declared
    type is in `SNIFFABLE_MIMETYPES` before treating the absence as a
    contradiction.

HEIC is an ISO-BMFF `ftyp` box. A major brand in `HEIC_BRANDS` is HEIC; a
codec-neutral one (`HEIF_STRUCTURAL_BRANDS`, `mif1`/`msf1`) is HEIC only when
a compatible brand of the box is in `HEIC_BRANDS`. AVIF shares the container
and returns `None`. Read at least 32 bytes to cover the brands.

Code that refuses a file for its type raises `InvalidFileTypeError` (`415`,
`INVALID_FILE_TYPE`), from here: it is what the `UploadStorage` of
[storage](storage.md) and `strip_image_metadata` of [images](images.md) use.

## Recap

- Trust the bytes (`sniff_mime`, `ImageMediaTypeEnum.matches`), not the
  `Content-Type`.
- `guess_media_type` gives the same answer on a laptop and in a slim
  container.
- Standard library and Pydantic only, no framework.
