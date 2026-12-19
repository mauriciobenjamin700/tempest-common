"""Decode an untrusted image so a truncated file always fails.

Needs Pillow, installed by the ``[image]`` extra. Importing this package does
not import Pillow; :func:`decode_image` does, on its first call.
"""

from tempest_common.images.decode import ImageStream as ImageStream
from tempest_common.images.decode import TruncatedImageError as TruncatedImageError
from tempest_common.images.decode import decode_image as decode_image

__all__: list[str] = [
    "ImageStream",
    "TruncatedImageError",
    "decode_image",
]
