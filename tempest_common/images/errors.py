"""The errors :func:`tempest_common.images.strip_image_metadata` raises.

Each class copies one ``tempest-fastapi-sdk`` exception (its HTTP status,
``code``, default message and parent) without inheriting from any framework:

* :class:`ImageDecodeError` -- ``ImageDecodeException``, ``422``
  ``IMAGE_DECODE_FAILED``;
* :class:`ImageTypeMismatchError` -- ``ImageTypeMismatchException``, ``415``
  ``IMAGE_TYPE_MISMATCH``, an
  :class:`~tempest_common.media.InvalidFileTypeError`;
* :class:`ImageFormatUnsupportedError` --
  ``ImageFormatUnsupportedException``, ``415`` ``IMAGE_FORMAT_UNSUPPORTED``,
  an :class:`~tempest_common.media.InvalidFileTypeError`;
* :class:`ImageTooLargeError` -- ``ImageTooLargeException``, ``413``
  ``IMAGE_TOO_LARGE``, a :class:`~tempest_common.errors.PayloadTooLargeError`.

The function never raises them directly: it calls
:func:`tempest_common.errors.make_error`, so a web layer that registers its
own subclass (:func:`tempest_common.errors.register_error_class`) gets that
subclass, and ``except <Class>`` still catches it.
"""

from __future__ import annotations

from tempest_common.errors import InvalidInputError, PayloadTooLargeError
from tempest_common.media.errors import InvalidFileTypeError


class ImageDecodeError(InvalidInputError):
    """Raised when the bytes are not an image the declared format can decode.

    Covers content no accepted decoder recognizes and a recognized image
    that is truncated or corrupt once its pixels are read.
    """

    status_code: int = 422
    message: str = "The image could not be decoded"
    code: str = "IMAGE_DECODE_FAILED"


class ImageTypeMismatchError(InvalidFileTypeError):
    """Raised when the image's real format differs from the declared one.

    The declared type is client-controlled; the decoder reads the real
    format from the bytes, and the two must agree.
    """

    status_code: int = 415
    message: str = "The image content does not match the declared type"
    code: str = "IMAGE_TYPE_MISMATCH"


class ImageFormatUnsupportedError(InvalidFileTypeError):
    """Raised when the declared type is not one the function can re-encode.

    Pillow ships no HEIC codec, so ``image/heic`` lands here, as does any
    value that is not an image media type at all.
    """

    status_code: int = 415
    message: str = "This image type cannot be processed"
    code: str = "IMAGE_FORMAT_UNSUPPORTED"


class ImageTooLargeError(PayloadTooLargeError):
    """Raised when the image has more pixels than the configured ceiling.

    The check reads the dimensions from the header, before any pixel is
    decoded, so a small file that would expand to gigabytes of pixels
    (a decompression bomb) is refused without being expanded.
    """

    status_code: int = 413
    message: str = "The image has more pixels than allowed"
    code: str = "IMAGE_TOO_LARGE"


__all__: list[str] = [
    "ImageDecodeError",
    "ImageFormatUnsupportedError",
    "ImageTooLargeError",
    "ImageTypeMismatchError",
]
