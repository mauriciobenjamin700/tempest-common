"""PDF generation and reading without a web framework.

Renders documents -- receipts, quotes, paginated reports, contracts,
vouchers -- through WeasyPrint from typed Pydantic payloads and Jinja2
templates the project can shadow file by file, and reads text layers,
pages and tables back through ``pypdf`` or ``pdfplumber``.

    from datetime import date
    from tempest_common.pdf import Party, PdfRenderer, ReceiptDocument

    renderer = PdfRenderer()
    pdf = await renderer.render_document(
        ReceiptDocument(
            issue_date=date.today(),
            issuer=Party(name="Acme LTDA"),
            payer=Party(name="Ana Souza"),
            amount_cents=125000,
            reference="Consultoria de julho/2026",
        ),
    )

Needs ``[pdf]`` (``weasyprint`` + ``jinja2`` + ``segno`` plus Pango and
fontconfig from the system), ``[pdf-read]`` (``pypdf``) or
``[pdf-layout]`` (``pdfplumber``). Imports are lazy: importing this
package needs none of them and loads each submodule on first attribute
access.

The FastAPI router (``make_pdf_router``, ``DocumentListSchema``,
``DocumentRequestSchema``, ``PDF_MEDIA_TYPE``, ``safe_filename``) stays
in ``tempest-fastapi-sdk``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tempest_common.lazy import load_lazy_attribute

if TYPE_CHECKING:
    from tempest_common.pdf.assets import (
        DEFAULT_MAX_ASSET_BYTES as DEFAULT_MAX_ASSET_BYTES,
    )
    from tempest_common.pdf.assets import (
        DEFAULT_REMOTE_TIMEOUT as DEFAULT_REMOTE_TIMEOUT,
    )
    from tempest_common.pdf.assets import AssetPolicy as AssetPolicy
    from tempest_common.pdf.assets import AssetRefused as AssetRefused
    from tempest_common.pdf.assets import UrlFetcher as UrlFetcher
    from tempest_common.pdf.assets import (
        UrlFetcherResponse as UrlFetcherResponse,
    )
    from tempest_common.pdf.assets import build_url_fetcher as build_url_fetcher
    from tempest_common.pdf.documents import (
        BUNDLED_DOCUMENTS as BUNDLED_DOCUMENTS,
    )
    from tempest_common.pdf.documents import Branding as Branding
    from tempest_common.pdf.documents import Clause as Clause
    from tempest_common.pdf.documents import (
        ContractDocument as ContractDocument,
    )
    from tempest_common.pdf.documents import LineItem as LineItem
    from tempest_common.pdf.documents import Party as Party
    from tempest_common.pdf.documents import PdfDocument as PdfDocument
    from tempest_common.pdf.documents import QuoteDocument as QuoteDocument
    from tempest_common.pdf.documents import ReceiptDocument as ReceiptDocument
    from tempest_common.pdf.documents import ReportColumn as ReportColumn
    from tempest_common.pdf.documents import ReportDocument as ReportDocument
    from tempest_common.pdf.documents import Signatory as Signatory
    from tempest_common.pdf.documents import VoucherDocument as VoucherDocument
    from tempest_common.pdf.errors import PdfDecryptError as PdfDecryptError
    from tempest_common.pdf.errors import PdfExtractError as PdfExtractError
    from tempest_common.pdf.errors import TemplateNotFound as TemplateNotFound
    from tempest_common.pdf.formatting import (
        MAX_EXTENSO_CENTS as MAX_EXTENSO_CENTS,
    )
    from tempest_common.pdf.formatting import MONTHS_PT_BR as MONTHS_PT_BR
    from tempest_common.pdf.formatting import format_cents as format_cents
    from tempest_common.pdf.formatting import format_date as format_date
    from tempest_common.pdf.formatting import format_date_long as format_date_long
    from tempest_common.pdf.formatting import format_document as format_document
    from tempest_common.pdf.formatting import format_quantity as format_quantity
    from tempest_common.pdf.formatting import (
        valor_por_extenso as valor_por_extenso,
    )
    from tempest_common.pdf.pages import PdfExtractorEnum as PdfExtractorEnum
    from tempest_common.pdf.pages import PdfPage as PdfPage
    from tempest_common.pdf.pages import PdfPagesResult as PdfPagesResult
    from tempest_common.pdf.pages import read_pdf_pages as read_pdf_pages
    from tempest_common.pdf.qr import QR_BORDER as QR_BORDER
    from tempest_common.pdf.qr import QR_ERROR_CORRECTION as QR_ERROR_CORRECTION
    from tempest_common.pdf.qr import QR_SCALE as QR_SCALE
    from tempest_common.pdf.qr import QrErrorLevel as QrErrorLevel
    from tempest_common.pdf.qr import qr_data_uri as qr_data_uri
    from tempest_common.pdf.reader import (
        DEFAULT_PAGE_MARKER as DEFAULT_PAGE_MARKER,
    )
    from tempest_common.pdf.reader import (
        DEFAULT_PARTIAL_PAGE_NOTICE as DEFAULT_PARTIAL_PAGE_NOTICE,
    )
    from tempest_common.pdf.reader import (
        DEFAULT_TRUNCATION_NOTICE as DEFAULT_TRUNCATION_NOTICE,
    )
    from tempest_common.pdf.reader import PageText as PageText
    from tempest_common.pdf.reader import (
        extract_pdf_pages as extract_pdf_pages,
    )
    from tempest_common.pdf.reader import extract_pdf_text as extract_pdf_text
    from tempest_common.pdf.renderer import (
        BUNDLED_TEMPLATE_DIR as BUNDLED_TEMPLATE_DIR,
    )
    from tempest_common.pdf.renderer import (
        DEFAULT_MAX_CONCURRENT_RENDERS as DEFAULT_MAX_CONCURRENT_RENDERS,
    )
    from tempest_common.pdf.renderer import PdfRenderer as PdfRenderer
    from tempest_common.pdf.renderer import (
        bundled_document_names as bundled_document_names,
    )
    from tempest_common.pdf.renderer import document_schema as document_schema

_LAZY_ATTRIBUTES: dict[str, str] = {
    "AssetPolicy": "tempest_common.pdf.assets",
    "AssetRefused": "tempest_common.pdf.errors",
    "BUNDLED_DOCUMENTS": "tempest_common.pdf.documents",
    "BUNDLED_TEMPLATE_DIR": "tempest_common.pdf.renderer",
    "Branding": "tempest_common.pdf.documents",
    "Clause": "tempest_common.pdf.documents",
    "ContractDocument": "tempest_common.pdf.documents",
    "DEFAULT_MAX_ASSET_BYTES": "tempest_common.pdf.assets",
    "DEFAULT_MAX_CONCURRENT_RENDERS": "tempest_common.pdf.renderer",
    "DEFAULT_PAGE_MARKER": "tempest_common.pdf.reader",
    "DEFAULT_PARTIAL_PAGE_NOTICE": "tempest_common.pdf.reader",
    "DEFAULT_REMOTE_TIMEOUT": "tempest_common.pdf.assets",
    "DEFAULT_TRUNCATION_NOTICE": "tempest_common.pdf.reader",
    "LineItem": "tempest_common.pdf.documents",
    "MAX_EXTENSO_CENTS": "tempest_common.pdf.formatting",
    "MONTHS_PT_BR": "tempest_common.pdf.formatting",
    "PageText": "tempest_common.pdf.reader",
    "Party": "tempest_common.pdf.documents",
    "PdfDecryptError": "tempest_common.pdf.errors",
    "PdfDocument": "tempest_common.pdf.documents",
    "PdfExtractError": "tempest_common.pdf.errors",
    "PdfExtractorEnum": "tempest_common.pdf.pages",
    "PdfPage": "tempest_common.pdf.pages",
    "PdfPagesResult": "tempest_common.pdf.pages",
    "PdfRenderer": "tempest_common.pdf.renderer",
    "QR_BORDER": "tempest_common.pdf.qr",
    "QR_ERROR_CORRECTION": "tempest_common.pdf.qr",
    "QR_SCALE": "tempest_common.pdf.qr",
    "QrErrorLevel": "tempest_common.pdf.qr",
    "QuoteDocument": "tempest_common.pdf.documents",
    "ReceiptDocument": "tempest_common.pdf.documents",
    "ReportColumn": "tempest_common.pdf.documents",
    "ReportDocument": "tempest_common.pdf.documents",
    "Signatory": "tempest_common.pdf.documents",
    "TemplateNotFound": "tempest_common.pdf.errors",
    "UrlFetcher": "tempest_common.pdf.assets",
    "UrlFetcherResponse": "tempest_common.pdf.assets",
    "VoucherDocument": "tempest_common.pdf.documents",
    "build_url_fetcher": "tempest_common.pdf.assets",
    "bundled_document_names": "tempest_common.pdf.renderer",
    "document_schema": "tempest_common.pdf.renderer",
    "extract_pdf_pages": "tempest_common.pdf.reader",
    "extract_pdf_text": "tempest_common.pdf.reader",
    "format_cents": "tempest_common.pdf.formatting",
    "format_date": "tempest_common.pdf.formatting",
    "format_date_long": "tempest_common.pdf.formatting",
    "format_document": "tempest_common.pdf.formatting",
    "format_quantity": "tempest_common.pdf.formatting",
    "qr_data_uri": "tempest_common.pdf.qr",
    "read_pdf_pages": "tempest_common.pdf.pages",
    "valor_por_extenso": "tempest_common.pdf.formatting",
}

__all__: list[str] = [
    "BUNDLED_DOCUMENTS",
    "BUNDLED_TEMPLATE_DIR",
    "DEFAULT_MAX_ASSET_BYTES",
    "DEFAULT_MAX_CONCURRENT_RENDERS",
    "DEFAULT_PAGE_MARKER",
    "DEFAULT_PARTIAL_PAGE_NOTICE",
    "DEFAULT_REMOTE_TIMEOUT",
    "DEFAULT_TRUNCATION_NOTICE",
    "MAX_EXTENSO_CENTS",
    "MONTHS_PT_BR",
    "QR_BORDER",
    "QR_ERROR_CORRECTION",
    "QR_SCALE",
    "AssetPolicy",
    "AssetRefused",
    "Branding",
    "Clause",
    "ContractDocument",
    "LineItem",
    "PageText",
    "Party",
    "PdfDecryptError",
    "PdfDocument",
    "PdfExtractError",
    "PdfExtractorEnum",
    "PdfPage",
    "PdfPagesResult",
    "PdfRenderer",
    "QrErrorLevel",
    "QuoteDocument",
    "ReceiptDocument",
    "ReportColumn",
    "ReportDocument",
    "Signatory",
    "TemplateNotFound",
    "UrlFetcher",
    "UrlFetcherResponse",
    "VoucherDocument",
    "build_url_fetcher",
    "bundled_document_names",
    "document_schema",
    "extract_pdf_pages",
    "extract_pdf_text",
    "format_cents",
    "format_date",
    "format_date_long",
    "format_document",
    "format_quantity",
    "qr_data_uri",
    "read_pdf_pages",
    "valor_por_extenso",
]

if not TYPE_CHECKING:

    def __getattr__(name: str) -> object:
        """Resolve a lazy export on first access (PEP 562).

        Args:
            name (str): The attribute name requested on ``tempest_common.pdf``.

        Returns:
            object: The exported symbol or submodule.

        Raises:
            AttributeError: When ``name`` is neither exported nor a submodule.
        """
        return load_lazy_attribute(__name__, name, _LAZY_ATTRIBUTES, globals())
