"""Spreadsheet reading and writing without a web framework.

The counterpart of :mod:`tempest_common.pdf`. A PDF is what you send when
the numbers are final; a spreadsheet is what you send when the recipient
has to sort, filter, re-total or audit them -- a budget, a price table, a
reconciliation, an export.

* :mod:`~tempest_common.spreadsheet.formats` -- Excel number formats
  pinned to pt-BR by the ``[$-416]`` language code.
* :mod:`~tempest_common.spreadsheet.styles` -- the visual theme as plain
  data, importable without ``openpyxl``.
* :mod:`~tempest_common.spreadsheet.writer` -- a row cursor with column
  specs (:class:`SheetWriter`, :class:`Column`, :class:`Formula`).
* :mod:`~tempest_common.spreadsheet.reader` -- ``.xlsx`` reading with ZIP
  and row limits (:func:`read_xlsx`, :func:`read_xlsx_as`,
  :func:`read_xlsx_sheets` and their ``*_async`` worker-thread variants).
* :mod:`~tempest_common.spreadsheet.google` -- public Google Sheets CSV
  (no extra needed) and ``.xlsx`` export readers.
* :mod:`~tempest_common.spreadsheet.errors` -- the framework-free error
  classes, always built through :func:`tempest_common.errors.make_error`.

Writing and reading ``.xlsx`` need the ``[spreadsheet]`` extra
(``openpyxl``). Imports are lazy: importing this package needs no extra
and loads each submodule on first attribute access.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tempest_common.lazy import load_lazy_attribute

if TYPE_CHECKING:
    from tempest_common.media import XLSX_MEDIA_TYPE as XLSX_MEDIA_TYPE
    from tempest_common.spreadsheet.errors import (
        GoogleSheetAccessError as GoogleSheetAccessError,
    )
    from tempest_common.spreadsheet.errors import (
        GoogleSheetRowError as GoogleSheetRowError,
    )
    from tempest_common.spreadsheet.errors import (
        InvalidSpreadsheetError as InvalidSpreadsheetError,
    )
    from tempest_common.spreadsheet.errors import (
        SheetNotFoundError as SheetNotFoundError,
    )
    from tempest_common.spreadsheet.errors import (
        SpreadsheetRowError as SpreadsheetRowError,
    )
    from tempest_common.spreadsheet.errors import (
        SpreadsheetTooLargeError as SpreadsheetTooLargeError,
    )
    from tempest_common.spreadsheet.formats import (
        BR_CURRENCY_FORMAT as BR_CURRENCY_FORMAT,
    )
    from tempest_common.spreadsheet.formats import (
        BR_CURRENCY_FORMAT_NO_SYMBOL as BR_CURRENCY_FORMAT_NO_SYMBOL,
    )
    from tempest_common.spreadsheet.formats import (
        BR_DATE_FORMAT as BR_DATE_FORMAT,
    )
    from tempest_common.spreadsheet.formats import (
        BR_DATETIME_FORMAT as BR_DATETIME_FORMAT,
    )
    from tempest_common.spreadsheet.formats import (
        BR_INTEGER_FORMAT as BR_INTEGER_FORMAT,
    )
    from tempest_common.spreadsheet.formats import (
        BR_PERCENT_FORMAT as BR_PERCENT_FORMAT,
    )
    from tempest_common.spreadsheet.formats import (
        BR_QUANTITY_FORMAT as BR_QUANTITY_FORMAT,
    )
    from tempest_common.spreadsheet.formats import (
        TEXT_FORMAT as TEXT_FORMAT,
    )
    from tempest_common.spreadsheet.google import (
        DEFAULT_GOOGLE_CSV_MAX_DOWNLOAD_BYTES as DEFAULT_GOOGLE_CSV_MAX_DOWNLOAD_BYTES,
    )
    from tempest_common.spreadsheet.google import (
        DEFAULT_GOOGLE_SHEET_MAX_DOWNLOAD_BYTES as DEFAULT_GOOGLE_SHEET_MAX_DOWNLOAD_BYTES,  # noqa: E501
    )
    from tempest_common.spreadsheet.google import (
        download_google_sheet_xlsx as download_google_sheet_xlsx,
    )
    from tempest_common.spreadsheet.google import (
        google_sheet_export_url as google_sheet_export_url,
    )
    from tempest_common.spreadsheet.google import (
        read_google_sheet as read_google_sheet,
    )
    from tempest_common.spreadsheet.google import (
        read_google_sheet_as as read_google_sheet_as,
    )
    from tempest_common.spreadsheet.google import (
        read_google_sheet_xlsx as read_google_sheet_xlsx,
    )
    from tempest_common.spreadsheet.reader import (
        DEFAULT_MAX_CONCURRENT_XLSX_READS as DEFAULT_MAX_CONCURRENT_XLSX_READS,
    )
    from tempest_common.spreadsheet.reader import (
        DEFAULT_XLSX_MAX_COMPRESSION_RATIO as DEFAULT_XLSX_MAX_COMPRESSION_RATIO,
    )
    from tempest_common.spreadsheet.reader import (
        DEFAULT_XLSX_MAX_ROWS as DEFAULT_XLSX_MAX_ROWS,
    )
    from tempest_common.spreadsheet.reader import (
        DEFAULT_XLSX_MAX_UNCOMPRESSED_BYTES as DEFAULT_XLSX_MAX_UNCOMPRESSED_BYTES,
    )
    from tempest_common.spreadsheet.reader import (
        XlsxCellValue as XlsxCellValue,
    )
    from tempest_common.spreadsheet.reader import XlsxSource as XlsxSource
    from tempest_common.spreadsheet.reader import read_xlsx as read_xlsx
    from tempest_common.spreadsheet.reader import read_xlsx_as as read_xlsx_as
    from tempest_common.spreadsheet.reader import (
        read_xlsx_as_async as read_xlsx_as_async,
    )
    from tempest_common.spreadsheet.reader import (
        read_xlsx_async as read_xlsx_async,
    )
    from tempest_common.spreadsheet.reader import (
        read_xlsx_sheets as read_xlsx_sheets,
    )
    from tempest_common.spreadsheet.reader import (
        read_xlsx_sheets_async as read_xlsx_sheets_async,
    )
    from tempest_common.spreadsheet.styles import (
        DEFAULT_SHEET_STYLE as DEFAULT_SHEET_STYLE,
    )
    from tempest_common.spreadsheet.styles import SheetStyle as SheetStyle
    from tempest_common.spreadsheet.writer import CellValue as CellValue
    from tempest_common.spreadsheet.writer import Column as Column
    from tempest_common.spreadsheet.writer import Formula as Formula
    from tempest_common.spreadsheet.writer import SheetWriter as SheetWriter
    from tempest_common.spreadsheet.writer import new_workbook as new_workbook
    from tempest_common.spreadsheet.writer import (
        workbook_to_bytes as workbook_to_bytes,
    )

_LAZY_ATTRIBUTES: dict[str, str] = {
    "BR_CURRENCY_FORMAT": "tempest_common.spreadsheet.formats",
    "BR_CURRENCY_FORMAT_NO_SYMBOL": "tempest_common.spreadsheet.formats",
    "BR_DATETIME_FORMAT": "tempest_common.spreadsheet.formats",
    "BR_DATE_FORMAT": "tempest_common.spreadsheet.formats",
    "BR_INTEGER_FORMAT": "tempest_common.spreadsheet.formats",
    "BR_PERCENT_FORMAT": "tempest_common.spreadsheet.formats",
    "BR_QUANTITY_FORMAT": "tempest_common.spreadsheet.formats",
    "CellValue": "tempest_common.spreadsheet.writer",
    "Column": "tempest_common.spreadsheet.writer",
    "DEFAULT_GOOGLE_CSV_MAX_DOWNLOAD_BYTES": "tempest_common.spreadsheet.google",
    "DEFAULT_GOOGLE_SHEET_MAX_DOWNLOAD_BYTES": "tempest_common.spreadsheet.google",
    "DEFAULT_MAX_CONCURRENT_XLSX_READS": "tempest_common.spreadsheet.reader",
    "DEFAULT_SHEET_STYLE": "tempest_common.spreadsheet.styles",
    "DEFAULT_XLSX_MAX_COMPRESSION_RATIO": "tempest_common.spreadsheet.reader",
    "DEFAULT_XLSX_MAX_ROWS": "tempest_common.spreadsheet.reader",
    "DEFAULT_XLSX_MAX_UNCOMPRESSED_BYTES": "tempest_common.spreadsheet.reader",
    "Formula": "tempest_common.spreadsheet.writer",
    "GoogleSheetAccessError": "tempest_common.spreadsheet.errors",
    "GoogleSheetRowError": "tempest_common.spreadsheet.errors",
    "InvalidSpreadsheetError": "tempest_common.spreadsheet.errors",
    "SheetNotFoundError": "tempest_common.spreadsheet.errors",
    "SheetStyle": "tempest_common.spreadsheet.styles",
    "SheetWriter": "tempest_common.spreadsheet.writer",
    "SpreadsheetRowError": "tempest_common.spreadsheet.errors",
    "SpreadsheetTooLargeError": "tempest_common.spreadsheet.errors",
    "TEXT_FORMAT": "tempest_common.spreadsheet.formats",
    "XLSX_MEDIA_TYPE": "tempest_common.media",
    "XlsxCellValue": "tempest_common.spreadsheet.reader",
    "XlsxSource": "tempest_common.spreadsheet.reader",
    "download_google_sheet_xlsx": "tempest_common.spreadsheet.google",
    "google_sheet_export_url": "tempest_common.spreadsheet.google",
    "new_workbook": "tempest_common.spreadsheet.writer",
    "read_google_sheet": "tempest_common.spreadsheet.google",
    "read_google_sheet_as": "tempest_common.spreadsheet.google",
    "read_google_sheet_xlsx": "tempest_common.spreadsheet.google",
    "read_xlsx": "tempest_common.spreadsheet.reader",
    "read_xlsx_as": "tempest_common.spreadsheet.reader",
    "read_xlsx_as_async": "tempest_common.spreadsheet.reader",
    "read_xlsx_async": "tempest_common.spreadsheet.reader",
    "read_xlsx_sheets": "tempest_common.spreadsheet.reader",
    "read_xlsx_sheets_async": "tempest_common.spreadsheet.reader",
    "workbook_to_bytes": "tempest_common.spreadsheet.writer",
}

__all__: list[str] = [
    "BR_CURRENCY_FORMAT",
    "BR_CURRENCY_FORMAT_NO_SYMBOL",
    "BR_DATETIME_FORMAT",
    "BR_DATE_FORMAT",
    "BR_INTEGER_FORMAT",
    "BR_PERCENT_FORMAT",
    "BR_QUANTITY_FORMAT",
    "DEFAULT_GOOGLE_CSV_MAX_DOWNLOAD_BYTES",
    "DEFAULT_GOOGLE_SHEET_MAX_DOWNLOAD_BYTES",
    "DEFAULT_MAX_CONCURRENT_XLSX_READS",
    "DEFAULT_SHEET_STYLE",
    "DEFAULT_XLSX_MAX_COMPRESSION_RATIO",
    "DEFAULT_XLSX_MAX_ROWS",
    "DEFAULT_XLSX_MAX_UNCOMPRESSED_BYTES",
    "TEXT_FORMAT",
    "XLSX_MEDIA_TYPE",
    "CellValue",
    "Column",
    "Formula",
    "GoogleSheetAccessError",
    "GoogleSheetRowError",
    "InvalidSpreadsheetError",
    "SheetNotFoundError",
    "SheetStyle",
    "SheetWriter",
    "SpreadsheetRowError",
    "SpreadsheetTooLargeError",
    "XlsxCellValue",
    "XlsxSource",
    "download_google_sheet_xlsx",
    "google_sheet_export_url",
    "new_workbook",
    "read_google_sheet",
    "read_google_sheet_as",
    "read_google_sheet_xlsx",
    "read_xlsx",
    "read_xlsx_as",
    "read_xlsx_as_async",
    "read_xlsx_async",
    "read_xlsx_sheets",
    "read_xlsx_sheets_async",
    "workbook_to_bytes",
]

if not TYPE_CHECKING:

    def __getattr__(name: str) -> object:
        """Resolve a lazy export on first access (PEP 562).

        Args:
            name (str): The attribute name requested on
                ``tempest_common.spreadsheet``.

        Returns:
            object: The exported symbol or submodule.

        Raises:
            AttributeError: When ``name`` is neither exported nor a submodule.
        """
        return load_lazy_attribute(__name__, name, _LAZY_ATTRIBUTES, globals())
