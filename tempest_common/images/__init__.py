"""Decode an untrusted image safely, and strip the metadata it carries.

:func:`decode_image` opens and decodes an image, failing on a truncated file
whatever Pillow's process-wide switch says. :func:`strip_image_metadata`
re-encodes a photo from its pixels alone, so the GPS position, the device and
the capture time do not reach the storage.

Needs Pillow, installed by the ``[image]`` extra. Importing this package does
not import Pillow; each function does, on its first call.
"""

from tempest_common.images.decode import ImageStream as ImageStream
from tempest_common.images.decode import TruncatedImageError as TruncatedImageError
from tempest_common.images.decode import decode_image as decode_image
from tempest_common.images.errors import ImageDecodeError as ImageDecodeError
from tempest_common.images.errors import (
    ImageFormatUnsupportedError as ImageFormatUnsupportedError,
)
from tempest_common.images.errors import ImageTooLargeError as ImageTooLargeError
from tempest_common.images.errors import (
    ImageTypeMismatchError as ImageTypeMismatchError,
)
from tempest_common.images.metadata import DEFAULT_JPEG_QUALITY as DEFAULT_JPEG_QUALITY
from tempest_common.images.metadata import (
    DEFAULT_MAX_IMAGE_PIXELS as DEFAULT_MAX_IMAGE_PIXELS,
)
from tempest_common.images.metadata import DEFAULT_WEBP_QUALITY as DEFAULT_WEBP_QUALITY
from tempest_common.images.metadata import (
    strip_image_metadata as strip_image_metadata,
)

__all__: list[str] = [
    "DEFAULT_JPEG_QUALITY",
    "DEFAULT_MAX_IMAGE_PIXELS",
    "DEFAULT_WEBP_QUALITY",
    "ImageDecodeError",
    "ImageFormatUnsupportedError",
    "ImageStream",
    "ImageTooLargeError",
    "ImageTypeMismatchError",
    "TruncatedImageError",
    "decode_image",
    "strip_image_metadata",
]
