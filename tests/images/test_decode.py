"""Tests for ``tempest_common.images.decode_image``.

The guarantee: a truncated file is refused whatever Pillow's process-wide
``LOAD_TRUNCATED_IMAGES`` switch says, and a complete one is accepted.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from pathlib import Path

import pytest
from PIL import Image, ImageFile

from tempest_common.images import ImageStream, TruncatedImageError, decode_image


def _encoded(fmt: str) -> bytes:
    """Encode a small gradient in ``fmt``.

    Args:
        fmt (str): Pillow format name.

    Returns:
        bytes: The encoded image.
    """
    image = Image.new("RGB", (32, 32))
    image.putdata([(x * 8, y * 8, 128) for y in range(32) for x in range(32)])
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.fixture
def truncated_switch_on() -> Iterator[None]:
    """Turn Pillow's global switch on, as ``import weasyprint`` does.

    Yields:
        None: Control, with the switch on.
    """
    previous = ImageFile.LOAD_TRUNCATED_IMAGES
    ImageFile.LOAD_TRUNCATED_IMAGES = True
    try:
        yield
    finally:
        ImageFile.LOAD_TRUNCATED_IMAGES = previous


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "GIF", "BMP"])
class TestDecodeImage:
    def test_complete_image_decodes(self, fmt: str) -> None:
        image = decode_image(_encoded(fmt))
        assert image.size == (32, 32)

    def test_truncated_image_is_refused(self, fmt: str) -> None:
        data = _encoded(fmt)
        with pytest.raises(OSError):
            decode_image(data[: len(data) // 2])

    def test_truncated_image_is_refused_with_the_switch_on(
        self, fmt: str, truncated_switch_on: None
    ) -> None:
        data = _encoded(fmt)
        with pytest.raises(OSError):
            decode_image(data[: len(data) // 2])


def test_switch_on_png_cut_raises_the_truncation_error(
    truncated_switch_on: None,
) -> None:
    """With the switch on Pillow pads the PNG; only the stream catches it."""
    data = _encoded("PNG")
    with pytest.raises(TruncatedImageError):
        decode_image(data[: len(data) // 2])


def test_reads_from_a_path(tmp_path: Path) -> None:
    path = tmp_path / "x.png"
    path.write_bytes(_encoded("PNG"))
    assert decode_image(path).size == (32, 32)
    assert decode_image(str(path)).size == (32, 32)


def test_truncated_error_is_an_oserror() -> None:
    assert issubclass(TruncatedImageError, OSError)


def test_stream_records_a_dry_read() -> None:
    stream = ImageStream(b"ab")
    assert stream.read(2) == b"ab"
    assert stream.starved is False
    assert stream.read(1) == b""
    assert stream.starved is True
