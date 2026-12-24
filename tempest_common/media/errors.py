"""The error for a file whose type is not the one accepted.

:class:`InvalidFileTypeError` copies ``tempest-fastapi-sdk``'s
``InvalidFileTypeException`` (``415`` ``INVALID_FILE_TYPE`` and its default
message) without inheriting from any framework. The modules that raise it
(:mod:`tempest_common.images`, :mod:`tempest_common.storage`) build it through
:func:`tempest_common.errors.make_error`, so a web layer that registers its
own subclass (:func:`tempest_common.errors.register_error_class`) gets that
subclass, and ``except InvalidFileTypeError`` still catches it.
"""

from __future__ import annotations

from tempest_common.errors import TempestError


class InvalidFileTypeError(TempestError):
    """Raised when a file's extension, media type or content is refused (``415``)."""

    status_code: int = 415
    message: str = "Invalid file type"
    code: str = "INVALID_FILE_TYPE"


__all__: list[str] = ["InvalidFileTypeError"]
