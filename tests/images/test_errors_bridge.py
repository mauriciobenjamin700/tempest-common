"""The SDK's image exceptions come out of ``strip_image_metadata`` when registered.

The class tree is the one the shim in ``tempest-fastapi-sdk`` declares:
``ImageTypeMismatchException(InvalidFileTypeException, ImageTypeMismatchError)``
and so on. The test proves the MRO is valid and that a caller catching the old
class, or its old parent, still catches the failure.
"""

from __future__ import annotations

import io
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from PIL import Image

from tempest_common.errors import (
    PayloadTooLargeError,
    TempestError,
    register_error_class,
)
from tempest_common.images import (
    ImageDecodeError,
    ImageFormatUnsupportedError,
    ImageTooLargeError,
    ImageTypeMismatchError,
    strip_image_metadata,
)
from tempest_common.media import InvalidFileTypeError


class FakeAppException(Exception):  # noqa: N818
    """Stand-in for the SDK's ``AppException``."""

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message or ""
        self.code = code or ""
        self.details: dict[str, Any] = dict(details or {})
        super().__init__(self.message)


class InvalidFileTypeException(FakeAppException, InvalidFileTypeError):  # noqa: N818
    """The SDK's ``415`` parent."""


class FileTooLargeException(FakeAppException, PayloadTooLargeError):  # noqa: N818
    """The SDK's ``413`` parent."""


class ImageDecodeException(FakeAppException, ImageDecodeError):  # noqa: N818
    """The SDK's decode failure."""


class ImageTypeMismatchException(  # noqa: N818
    InvalidFileTypeException, ImageTypeMismatchError
):
    """The SDK's mismatch, a child of its ``415``."""


class ImageFormatUnsupportedException(  # noqa: N818
    InvalidFileTypeException, ImageFormatUnsupportedError
):
    """The SDK's unsupported format, a child of its ``415``."""


class ImageTooLargeException(FileTooLargeException, ImageTooLargeError):  # noqa: N818
    """The SDK's pixel ceiling, a child of its ``413``."""


PAIRS: list[tuple[type[TempestError], type[TempestError]]] = [
    (ImageDecodeError, ImageDecodeException),
    (ImageTypeMismatchError, ImageTypeMismatchException),
    (ImageFormatUnsupportedError, ImageFormatUnsupportedException),
    (ImageTooLargeError, ImageTooLargeException),
]
"""Framework-free class -> the subclass the SDK registers."""


def png() -> bytes:
    """Encode a small PNG.

    Returns:
        bytes: The file.
    """
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20)).save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def registered() -> Iterator[None]:
    """Register every SDK class and restore the registry after."""
    previous = [(base, register_error_class(base, sub)) for base, sub in PAIRS]
    yield
    for base, old in previous:
        register_error_class(base, old)


@pytest.mark.parametrize(
    ("call", "expected", "parent", "status", "code"),
    [
        (
            lambda: strip_image_metadata(b"nope", "image/png"),
            ImageDecodeException,
            FakeAppException,
            422,
            "IMAGE_DECODE_FAILED",
        ),
        (
            lambda: strip_image_metadata(png(), "image/jpeg"),
            ImageTypeMismatchException,
            InvalidFileTypeException,
            415,
            "IMAGE_TYPE_MISMATCH",
        ),
        (
            lambda: strip_image_metadata(png(), "image/heic"),
            ImageFormatUnsupportedException,
            InvalidFileTypeException,
            415,
            "IMAGE_FORMAT_UNSUPPORTED",
        ),
        (
            lambda: strip_image_metadata(png(), "image/png", max_pixels=399),
            ImageTooLargeException,
            FileTooLargeException,
            413,
            "IMAGE_TOO_LARGE",
        ),
    ],
)
def test_the_old_class_and_its_parent_catch_the_failure(
    registered: None,
    call: Callable[[], bytes],
    expected: type[FakeAppException],
    parent: type[FakeAppException],
    status: int,
    code: str,
) -> None:
    with pytest.raises(parent) as caught:
        call()
    assert type(caught.value) is expected
    assert isinstance(caught.value, TempestError)
    assert (caught.value.status_code, caught.value.code) == (status, code)
