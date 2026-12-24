"""A truncated logo or photo is refused whatever Pillow's global switch says.

``import weasyprint`` (the ``[pdf]`` and ``[slides]`` extras) runs
``ImageFile.LOAD_TRUNCATED_IMAGES = True``, a process-wide Pillow switch.
From then on Pillow fills the missing tail of a cut file with gray instead
of raising, so each share path that decodes an image goes through
:class:`~tempest_common.images.ImageStream`. Each test turns the switch on
and runs one of those paths on half a file.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image, ImageFile

from tempest_common.share import (
    DEFAULT_FONT_CANDIDATES,
    ShareCardRenderer,
    ShareFrameRenderer,
    ShareFrameSchema,
    render_qr,
)

FORMATS: tuple[str, ...] = ("PNG", "JPEG", "GIF", "BMP", "WEBP")


def _encode(fmt: str) -> bytes:
    """Encode a noisy RGB image, so every cut lands inside pixel data.

    Args:
        fmt (str): Pillow format name.

    Returns:
        bytes: The complete encoded image.
    """
    image = Image.effect_noise((64, 48), 60).convert("RGB")
    if fmt == "GIF":
        image = image.convert("P")
    buffer = io.BytesIO()
    image.save(buffer, fmt)
    return buffer.getvalue()


def _qr_logo(data: bytes) -> object:
    """Draw a QR code with ``data`` as the logo.

    Args:
        data (bytes): Encoded image.

    Returns:
        object: The PNG.
    """
    return render_qr("https://example.com/s/1", logo=data)


def _card_logo(data: bytes) -> object:
    """Build a card renderer with ``data`` as the logo.

    Args:
        data (bytes): Encoded image.

    Returns:
        object: The renderer.
    """
    return ShareCardRenderer(logo=data)


def _frame_photo(data: bytes) -> object:
    """Render a frame with ``data`` as the photo.

    Args:
        data (bytes): Encoded image.

    Returns:
        object: The PNG.
    """
    return ShareFrameRenderer().render(
        ShareFrameSchema(url="https://example.com/s/1", title="Ana"), photo=data
    )


PATHS: dict[str, Callable[[bytes], object]] = {
    "render_qr.logo": _qr_logo,
    "ShareCardRenderer.logo": _card_logo,
    "ShareFrameRenderer.photo": _frame_photo,
}


@pytest.fixture(autouse=True)
def lenient_pillow(monkeypatch: pytest.MonkeyPatch) -> None:
    """Put Pillow in the state ``import weasyprint`` leaves it in.

    Args:
        monkeypatch (pytest.MonkeyPatch): Restores the switch afterwards.
    """
    monkeypatch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", True)


def _skip_without_font(name: str) -> None:
    """Skip the renderers that need a font on a machine without one.

    Args:
        name (str): Key of :data:`PATHS`.
    """
    if name != "render_qr.logo" and not any(
        Path(regular).is_file() for regular, _ in DEFAULT_FONT_CANDIDATES
    ):
        pytest.skip("no system TrueType font (install fonts-dejavu-core)")


@pytest.mark.parametrize("fmt", FORMATS)
@pytest.mark.parametrize("name", list(PATHS))
def test_half_a_file_is_refused(name: str, fmt: str) -> None:
    """Half of the file raises ``ValueError`` on every path."""
    _skip_without_font(name)
    data = _encode(fmt)
    with pytest.raises(ValueError, match="not a decodable image"):
        PATHS[name](data[: len(data) // 2])


@pytest.mark.parametrize("fmt", FORMATS)
@pytest.mark.parametrize("name", list(PATHS))
def test_the_whole_file_is_accepted(name: str, fmt: str) -> None:
    """The complete file still renders on every path."""
    _skip_without_font(name)
    assert PATHS[name](_encode(fmt)) is not None
