"""The specific errors :mod:`tempest_common.pdf` raises.

Each class copies one ``tempest-fastapi-sdk`` exception -- its category,
``code``, HTTP ``status_code`` and default message -- without inheriting
from any framework (names from ``tempest-fastapi-sdk`` 1.3.5):

* :class:`AssetRefused` -- ``AssetRefused``, ``422`` ``PDF_ASSET_REFUSED``;
* :class:`TemplateNotFound` -- ``TemplateNotFound``, ``404``
  ``PDF_TEMPLATE_NOT_FOUND``;
* :class:`PdfDecryptError` -- ``PdfDecryptError``, ``400``
  ``PDF_DECRYPT_FAILED``;
* :class:`PdfExtractError` -- ``PdfExtractError``, ``422``
  ``PDF_EXTRACT_FAILED``.

The modules of this package never raise them directly: they call
:func:`tempest_common.errors.make_error`, so a web layer that registers its
own subclass (:func:`tempest_common.errors.register_error_class`) gets that
subclass instead, and ``except <Class>`` still catches it.
"""

from __future__ import annotations

from tempest_common.errors import InvalidInputError, NotFoundError


class AssetRefused(InvalidInputError):  # noqa: N818
    """Raised when a template tried to load something the policy denies.

    Carries every refusal from one render rather than the first, so a
    template with three blocked references is fixed in one pass.
    """

    code: str = "PDF_ASSET_REFUSED"
    message: str = "The document referenced an asset that is not allowed"


class TemplateNotFound(NotFoundError):  # noqa: N818
    """Raised when neither the project nor the package has the template."""

    code: str = "PDF_TEMPLATE_NOT_FOUND"
    message: str = "Template not found"


class PdfDecryptError(InvalidInputError):
    """The PDF is encrypted and the supplied password was wrong or absent."""

    message: str = "PDF is encrypted. Provide the correct password."
    code: str = "PDF_DECRYPT_FAILED"
    status_code: int = 400


class PdfExtractError(InvalidInputError):
    """Parsing the PDF failed for a reason that is not a wrong password."""

    message: str = "Failed to extract PDF content."
    code: str = "PDF_EXTRACT_FAILED"
    status_code: int = 422


__all__: list[str] = [
    "AssetRefused",
    "PdfDecryptError",
    "PdfExtractError",
    "TemplateNotFound",
]
