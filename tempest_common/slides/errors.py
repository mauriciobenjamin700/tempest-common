"""The specific errors :mod:`tempest_common.slides` raises.

Each class copies one ``tempest-fastapi-sdk`` exception -- its category,
``code``, HTTP ``status_code`` and default message -- without inheriting
from any framework (names from ``tempest-fastapi-sdk`` 1.9.0):

* :class:`SlideSourceEmptyError` -- ``SlideSourceEmptyError``, ``422``
  ``SLIDES_SOURCE_EMPTY``;
* :class:`SlideSourceTooLargeError` -- ``SlideSourceTooLargeError``, ``413``
  ``SLIDES_SOURCE_TOO_LARGE``;
* :class:`MarkdownArchiveError` -- ``MarkdownArchiveError``, ``422``
  ``MARKDOWN_ARCHIVE_INVALID``.

The modules of this package never raise them directly: they call
:func:`tempest_common.errors.make_error`, so a web layer that registers its
own subclass (:func:`tempest_common.errors.register_error_class`) gets that
subclass instead, and ``except <Class>`` still catches it.

None of them echoes the text it refused: the source is whatever the user
typed, so a size limit or the archive check that failed is reported through
``details`` instead.
"""

from __future__ import annotations

from tempest_common.errors import (
    InvalidInputError,
    PayloadTooLargeError,
    make_error,
)


class SlideSourceEmptyError(InvalidInputError):
    """Raised when the text to parse or render is empty or whitespace."""

    code: str = "SLIDES_SOURCE_EMPTY"
    message: str = "The source text is empty"


class SlideSourceTooLargeError(PayloadTooLargeError):
    """Raised when the text to parse or render exceeds the configured limit.

    ``details["limit"]`` is the maximum length, in characters. The class
    ``message`` holds the ``{limit}`` placeholder; the parsers and
    renderers raise it already filled in.
    """

    code: str = "SLIDES_SOURCE_TOO_LARGE"
    message: str = "The source text exceeds the maximum of {limit} characters"


class MarkdownArchiveError(InvalidInputError):
    """Raised when a Markdown archive cannot be turned into a document.

    ``details["reason"]`` says which check failed — ``not_a_zip``,
    ``unsafe_member``, ``too_large``, ``too_many_members``,
    ``no_markdown`` or ``not_utf8`` — so a client can branch without parsing
    prose. The member name of an unsafe entry is never included: it is
    attacker-chosen text.
    """

    code: str = "MARKDOWN_ARCHIVE_INVALID"
    message: str = "The archive is not a valid Markdown bundle"


def source_too_large(limit: int) -> SlideSourceTooLargeError:
    """Build the error for a source longer than ``limit``.

    Args:
        limit (int): The maximum length, in characters.

    Returns:
        SlideSourceTooLargeError: The error, or its registered subclass,
        with the limit in the message and in ``details``.
    """
    return make_error(
        SlideSourceTooLargeError,
        SlideSourceTooLargeError.message.format(limit=limit),
        details={"limit": limit},
    )


def missing_extra_message(package: str) -> str:
    """Build the error raised when a renderer's engine is not installed.

    Every engine of this package is imported at first use, so a project
    without the extra fails at the first render — with the extra to install
    named, instead of a bare ``No module named 'pptx'``.

    Args:
        package (str): The distribution that failed to import.

    Returns:
        str: The message, naming the ``[slides]`` extra.
    """
    return (
        f"Rendering slides needs {package}. Install the extra: "
        'pip install "tempest-common[slides]" '
        "(tempest-fastapi-sdk[slides] brings it too)."
    )


__all__: list[str] = [
    "MarkdownArchiveError",
    "SlideSourceEmptyError",
    "SlideSourceTooLargeError",
    "missing_extra_message",
    "source_too_large",
]
