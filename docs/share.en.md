---
description: "Link previews without a framework: an escaped Open Graph page, a 1200x630 PNG card, QR codes with a logo and a shareable frame, in the [image] extra."
---

# Sharing and QR codes

When someone pastes a link into WhatsApp, Telegram, Instagram or X, the
network fetches that URL and builds the preview (image, title and
description) from the **Open Graph** tags in the HTML it gets back. Those
crawlers **do not run JavaScript**, so whoever answers the link has to return
the HTML with the tags already in it.

`tempest_common.share` has the four pieces of that, without a framework:

| Piece | What it does |
| --- | --- |
| `render_share_page` | writes the HTML with the tags of a `SharePreviewSchema` |
| `ShareCardRenderer` | draws the 1200×630 card the preview shows |
| `render_qr` | produces the PNG of a QR code with the logo in the middle |
| `ShareFrameRenderer` | draws the image a person posts, with the QR code inside |

!!! info "Required extra"
    ```bash
    uv add "tempest-common[image]"
    ```
    Brings in `pillow` and `segno`. The page (`render_share_page` and the
    schemas) works on the base install. The card and the frame write text, so
    they also need a TrueType font on the machine: see
    [Font on the server](#font-on-the-server).

The FastAPI router (`make_share_router`, `ShareResolver`, `PNG_MEDIA_TYPE`),
which serves the page and the card per item, with `ETag` and `304`, stays in
`tempest-fastapi-sdk`.

## Complete example: the item page

```python
from tempest_common.share import SharePreviewSchema, render_share_page

preview: SharePreviewSchema = SharePreviewSchema(
    title="Ride Teresina → Fortaleza",
    description="Friday, 6pm · book your seat in the app",
    redirect_url="https://app.example.com/rides/42",
)
page: str = render_share_page(
    preview,
    url="https://api.example.com/s/42",
    image_url="https://api.example.com/s/42/og.png",
    image_width=1200,
    image_height=630,
    site_name="BusCar",
    locale="en_US",
    link_text="Open in the app",
)
tags: list[str] = [line.strip() for line in page.splitlines() if "<meta" in line]
print(tags[2])  # <meta property="og:type" content="website">
print(tags[3])  # <meta property="og:title" content="Ride Teresina → Fortaleza">
print('<html lang="en">' in page)  # True
```

Piece by piece:

- **`redirect_url`** is where the **person** who clicks the link goes. The
  page sends the browser there with `<meta http-equiv="refresh">` and shows a
  visible link (`link_text`) for when refresh is blocked.
- **`url`** becomes `og:url` and `<link rel=canonical>`. Pass the page's
  public URL, from your configuration; behind a reverse proxy, the address the
  request shows is the internal one.
- **`image_url`** must be absolute and public. With `None` the page goes out
  without an image and `twitter:card` becomes `summary`.

### What is escaped, and what is refused

Every value that enters the HTML goes through `html.escape(..., quote=True)`.
Escaping is not enough for a URL: `javascript:alert(1)` still runs inside
`href` after escaping. So the schema's `redirect_url`, `canonical_url` and
`image_url` only accept an **absolute** `http`/`https` URL:

```python
from pydantic import ValidationError

from tempest_common.share import SharePreviewSchema, render_share_page

hostile: SharePreviewSchema = SharePreviewSchema(
    title='"><script>alert(1)</script>',
    description="x",
    redirect_url="https://app.example.com",
)
page: str = render_share_page(hostile, url="https://a.example.com/s/1", image_url=None)
print("<script>" in page)  # False

for url in ("javascript:alert(1)", "/path", "//host/x"):
    try:
        SharePreviewSchema(title="x", description="x", redirect_url=url)
    except ValidationError as error:
        print(error.errors()[0]["type"])  # value_error
```

!!! warning "The function's `url=` and `image_url=` skip the schema"
    `render_share_page` escapes both but does not check their scheme: they
    come from your configuration, not from the user. If they come from
    outside, validate them first with `require_absolute_http_url`, the check
    the schemas use.

## Complete example: the PNG card

```python
from tempest_common.share import (
    ShareCardLineSchema,
    ShareCardRenderer,
    ShareCardSchema,
)

renderer: ShareCardRenderer = ShareCardRenderer(
    background=("#0b3d91", "#061f4a"),
    accent_color="#ffd166",
)
png: bytes = renderer.render(
    ShareCardSchema(
        brand="BusCar",
        kicker="Ride available",
        title="Teresina → Fortaleza",
        lines=[
            ShareCardLineSchema(icon="→", text="Stops: Piripiri · Sobral"),
            ShareCardLineSchema(icon="★", text="Friday, 11/21 at 6pm"),
        ],
        chips=["R$ 80 per seat", "3 seats"],
        footer="Driver: Ana Souza (4.9)",
    )
)
print(png[:4])  # b'\x89PNG'
```

![1200x630 share card with brand, route, stops, time, price and seat chips and the driver's name](assets/share-card.png)

(The image shows the Portuguese version of the same card.)

The layout, top to bottom:

| Field | Where | When it does not fit |
| --- | --- | --- |
| `brand` | top, accent color | the font shrinks, then the text is cut with `…` |
| `kicker` | under the brand, muted color | the font shrinks, then the text is cut |
| `title` | bold, from 72 px down to 48 px on one line | the font shrinks to 48 px; if it still does not fit, wraps to two lines at 56 px, then is cut |
| `lines` | accent-colored icon + text | a line that does not fit above the chips is dropped |
| `chips` | rounded labels | a chip that would cross the margin is dropped |
| `footer` | bottom, muted color | the font shrinks, then the text is cut |

Every text stays on one line: line breaks and repeated spaces become one
space. No text leaves the margin —
`tests/share/test_card.py::TestRender::test_long_text_stays_inside_margins`
pins that with 80 words in every field.

The renderer takes any color Pillow understands (`"#0b3d91"`,
`"rgb(11, 61, 145)"`, `"navy"`) and a `logo` (`bytes` or `Path`), drawn at the
top right. An invalid color, a logo that is not an image and a missing font
fail **at construction**, at boot, not at the first share.

!!! tip "The icon is a character of the font"
    `icon` is drawn with the card's font. `→`, `★`, `✓` and `·` exist in
    DejaVu. A color emoji does not, and comes out as a box.

`renderer.fingerprint` is the hash of the colors, the fonts and the logo, and
`card_etag(renderer, version, item_id)` builds the card's weak `ETag` with it:
changing the brand color invalidates every cached card.

## Complete example: a QR code with a logo

The logo covers modules of the QR code. Error correction makes up for that:
level `H` recovers up to 30% of the symbol. `render_qr` always generates at
level `H`, never Micro QR, and pastes the logo on a white frame.

```python
import io

from PIL import Image

from tempest_common.share import MAX_QR_LOGO_FRACTION, render_qr

buffer: io.BytesIO = io.BytesIO()
Image.new("RGB", (400, 400), "#0b3d91").save(buffer, "PNG")

png: bytes = render_qr("https://app.example.com/s/42", logo=buffer.getvalue())
print(png[:4])  # b'\x89PNG'
print(MAX_QR_LOGO_FRACTION)  # 0.35

try:
    render_qr("https://app.example.com/s/42", logo=buffer.getvalue(), logo_fraction=0.4)
except ValueError as error:
    print(error)  # logo_fraction must be in (0, 0.35], got 0.4
```

![Black and white QR code with a rounded blue square and a yellow letter B in the middle](assets/qr-logo.png)

`scale` is pixels per module: for large prints, raise `scale` instead of
enlarging the finished PNG. `border` is the white margin in modules, and 4 is
what the standard asks for.

### How much logo fits

The ceiling comes from a measurement with `segno` 1.6.6 and `zxing-cpp` 3.1.1:
`scale=10`, square opaque logo, a 30-character link (QR version 4) and a
64-character one (version 7). "Degraded" is the image shrunk and blurred in
four combinations, imitating a camera photo:

| Logo side (fraction of the QR) | 30-char link: clean / degraded | 64-char link: clean / degraded |
| --- | --- | --- |
| 20% to 35% | reads / 4 of 4 | reads / 4 of 4 |
| 40% | fails / 0 of 4 | reads / 2 of 4 |
| 45% | fails / 0 of 4 | fails / 0 of 4 |

Hence the default `DEFAULT_QR_LOGO_FRACTION = 0.25` and the ceiling
`MAX_QR_LOGO_FRACTION = 0.35`, the last value that read in every case.
`tests/share/test_qr.py` decodes the QR code at the default and at the
ceiling, for both links, and confirms that 40% stops reading the short one.

!!! warning "This measures a reader, not a camera"
    The table was measured by decoding the image with `zxing-cpp`, not by
    pointing a phone at it. Before printing in bulk, test the final QR code
    with two or three different cameras.

!!! note "`render_qr` or `qr_data_uri`?"
    [`tempest_common.pdf`](pdf.md) has another generator, `qr_data_uri`. Both
    draw the same symbol for the same text (`tests/share/test_qr.py` compares
    the pixels), and what changes is the packaging: `qr_data_uri` returns a
    `data:` URI without a logo, at the scale and margin calibrated for the PDF
    voucher, and only uses `segno`; `render_qr` returns PNG bytes, takes a
    logo and uses Pillow. Going into a template's `<img src>`: `qr_data_uri`.
    Going to a person: `render_qr`.

## Complete example: the frame to post

The frame is the image a person posts on a status or in a group. It carries
its own way back: the QR code, for whoever sees the image on another screen,
and the written link, for whoever cannot scan.

```python
from tempest_common.share import (
    ShareFrameLayoutEnum,
    ShareFrameRenderer,
    ShareFrameSchema,
)

renderer: ShareFrameRenderer = ShareFrameRenderer(accent_color="#ffd166")
frame: ShareFrameSchema = ShareFrameSchema(
    url="https://app.example.com/s/42",
    title="Ana Souza",
    subtitle="Teresina → Fortaleza · Friday, 6pm",
    brand="BusCar",
    caption="Scan and book your seat",
)
for layout in ShareFrameLayoutEnum:
    png: bytes = renderer.render(frame, layout=layout)
    print(layout, png[:4])
```

| Vertical (`STORY`, 1080×1920), for the status | Square (`SQUARE`, 1080×1080), for a chat or a group |
| --- | --- |
| ![Vertical frame: logo and BusCar at the top, round photo with a yellow ring, name, route, QR code with a logo on a white panel, link and call to action](assets/share-frame-story.png) | ![Square frame: logo and BusCar at the top, round photo beside the name and the route, QR code with a logo on a white panel, link and call to action](assets/share-frame-square.png) |

(The images show the Portuguese version, with a photo and a logo.)

- **`ShareFrameRenderer`** takes the same arguments as `ShareCardRenderer`:
  colors, `logo`, `font_path`.
- **`photo=`** is the person's photo, as `bytes`, cropped into a circle with
  the EXIF orientation applied. Without a photo, the circle carries the
  initials of `title` (`"Ana Souza"` becomes `AS`). A photo that does not
  open, or has more than `MAX_PHOTO_PIXELS`, raises `ValueError`.
- **`show_url=True`** writes the link without `https://` under the QR code.

!!! tip "Why the photo is `bytes`, not a URL"
    Fetching on the server a URL that came from the client opens the door to
    SSRF. Read the photo from your storage, where it was already validated at
    upload.

## Off the event loop

Drawing is CPU work, and the renderers are synchronous: in an async route,
call them with `asyncio.to_thread(renderer.render, card)`. Measured with
Pillow 13.0.0 on WSL2, mean of 50: about 38 ms per card, 14 ms per QR code
with a logo and 128 ms per vertical frame with a photo and a logo.

## Font on the server

A `python:3.12-slim` image ships no TrueType font, and without one
`ShareCardRenderer()` and `ShareFrameRenderer()` raise `FileNotFoundError` at
construction. Two ways out:

- install the font: `apt-get install fonts-dejavu-core` on Debian/Ubuntu;
- or pass the file as `font_path=` and `bold_font_path=`. An explicit path
  that does not exist is an error: the renderer does not look for another
  font in its place.

The package does not fall back to Pillow's bundled font on purpose. Measured
on Pillow 13.0.0, that font draws `ã` and `→` with the same box as a missing
character (`U+F0000`): a Portuguese preview would come out full of squares,
without any error. The search order is `DEFAULT_FONT_CANDIDATES`.

## Recap

- **`render_share_page`** writes the HTML with the Open Graph and Twitter
  tags, all escaped; **`SharePreviewSchema`** refuses any URL that is not
  absolute `http`/`https`.
- **`ShareCardRenderer`** draws the 1200×630 card; long text shrinks, wraps or
  is cut, and never leaves the margin.
- **`render_qr`** generates the QR code at level `H` with the logo at 25% of
  the side, and refuses above 35%.
- **`ShareFrameRenderer`** draws the frame in `STORY` and `SQUARE`.
- The `[image]` extra (`pillow`, `segno`) and a TrueType font; the page and
  the schemas work on the base install.
