"""Link previews for shared items: the Open Graph page, its card and QR codes.

A link shared on WhatsApp, Telegram, Instagram or X becomes a preview
built from the Open Graph tags of the HTML the URL returns, fetched by a
crawler that runs no JavaScript. :func:`render_share_page` writes that HTML
from a :class:`SharePreviewSchema`, and :class:`ShareCardRenderer` draws the
1200x630 PNG the preview shows::

    from tempest_common.share import (
        ShareCardRenderer,
        ShareCardSchema,
        SharePreviewSchema,
        render_share_page,
    )

    preview = SharePreviewSchema(
        title="Teresina → Fortaleza",
        description="Sexta, 18h",
        redirect_url="https://app.example.com/caronas/42",
        card=ShareCardSchema(title="Teresina → Fortaleza"),
    )
    html = render_share_page(
        preview,
        url="https://api.example.com/s/42",
        image_url="https://api.example.com/s/42/og.png",
    )
    png = ShareCardRenderer().render(preview.card)

For the image someone posts rather than the preview a link gets,
:class:`ShareFrameRenderer` draws a frame — story or square — with a QR
code in the middle, and :func:`render_qr` draws the QR code alone, both
with the brand logo inside the code at a measured, capped size.
(:func:`tempest_common.pdf.qr_data_uri` is the other QR helper: a ``data:``
URI without a logo, calibrated for the voucher template.)

The page needs nothing beyond the base install; the renderers need the
``[image]`` extra (``pillow``, ``segno``) and, for the card and the frame, a
TrueType font on the machine (``fonts-dejavu-core`` on Debian/Ubuntu).
Importing this package needs neither: Pillow is imported when a renderer is
built.

The FastAPI router (``make_share_router``, ``ShareResolver``,
``PNG_MEDIA_TYPE``) stays in ``tempest-fastapi-sdk``.
"""

from tempest_common.share.card import (
    DEFAULT_FONT_CANDIDATES as DEFAULT_FONT_CANDIDATES,
)
from tempest_common.share.card import OG_IMAGE_HEIGHT as OG_IMAGE_HEIGHT
from tempest_common.share.card import OG_IMAGE_WIDTH as OG_IMAGE_WIDTH
from tempest_common.share.card import ShareCardRenderer as ShareCardRenderer
from tempest_common.share.card import card_etag as card_etag
from tempest_common.share.frame import LAYOUTS as LAYOUTS
from tempest_common.share.frame import MAX_PHOTO_PIXELS as MAX_PHOTO_PIXELS
from tempest_common.share.frame import ShareFrameRenderer as ShareFrameRenderer
from tempest_common.share.page import render_share_page as render_share_page
from tempest_common.share.qr import (
    DEFAULT_QR_LOGO_FRACTION as DEFAULT_QR_LOGO_FRACTION,
)
from tempest_common.share.qr import MAX_QR_LOGO_FRACTION as MAX_QR_LOGO_FRACTION
from tempest_common.share.qr import render_qr as render_qr
from tempest_common.share.schemas import (
    ShareCardLineSchema as ShareCardLineSchema,
)
from tempest_common.share.schemas import ShareCardSchema as ShareCardSchema
from tempest_common.share.schemas import (
    ShareFrameLayoutEnum as ShareFrameLayoutEnum,
)
from tempest_common.share.schemas import ShareFrameSchema as ShareFrameSchema
from tempest_common.share.schemas import SharePreviewSchema as SharePreviewSchema
from tempest_common.share.schemas import (
    require_absolute_http_url as require_absolute_http_url,
)

__all__: list[str] = [
    "DEFAULT_FONT_CANDIDATES",
    "DEFAULT_QR_LOGO_FRACTION",
    "LAYOUTS",
    "MAX_PHOTO_PIXELS",
    "MAX_QR_LOGO_FRACTION",
    "OG_IMAGE_HEIGHT",
    "OG_IMAGE_WIDTH",
    "ShareCardLineSchema",
    "ShareCardRenderer",
    "ShareCardSchema",
    "ShareFrameLayoutEnum",
    "ShareFrameRenderer",
    "ShareFrameSchema",
    "SharePreviewSchema",
    "card_etag",
    "render_qr",
    "render_share_page",
    "require_absolute_http_url",
]
