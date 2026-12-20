"""The specific errors :mod:`tempest_common.spreadsheet` raises.

Each class copies one ``tempest-fastapi-sdk`` exception -- its category,
``code``, HTTP ``status_code`` and default message -- without inheriting
from any framework (names from ``tempest-fastapi-sdk`` 1.3.5):

* :class:`InvalidSpreadsheetError` -- ``InvalidSpreadsheetError``, ``422``
  ``SPREADSHEET_INVALID``;
* :class:`SheetNotFoundError` -- ``SheetNotFoundError``, ``422``
  ``SPREADSHEET_SHEET_NOT_FOUND``;
* :class:`SpreadsheetRowError` -- ``SpreadsheetRowError``, ``422``
  ``SPREADSHEET_ROW_INVALID``;
* :class:`SpreadsheetTooLargeError` -- ``SpreadsheetTooLargeError``, ``413``
  ``SPREADSHEET_TOO_LARGE``;
* :class:`GoogleSheetAccessError` -- ``GoogleSheetAccessError``, ``502``
  ``GOOGLE_SHEET_UNAVAILABLE``;
* :class:`GoogleSheetRowError` -- ``GoogleSheetRowError``, ``422``
  ``GOOGLE_SHEET_ROW_INVALID`` (subclass of :class:`SpreadsheetRowError`).

The modules of this package never raise them directly: they call
:func:`tempest_common.errors.make_error`, so a web layer that registers its
own subclass (:func:`tempest_common.errors.register_error_class`) gets that
subclass instead, and ``except <Class>`` still catches it.
"""

from __future__ import annotations

from tempest_common.errors import InvalidInputError, PayloadTooLargeError, TempestError


class InvalidSpreadsheetError(InvalidInputError):
    """The source is not an ``.xlsx`` workbook.

    Raised for anything ``openpyxl`` cannot open as one: a CSV or an old
    binary ``.xls`` renamed to ``.xlsx``, an empty upload, a ZIP that is
    not an Office document. ``details["reason"]`` carries the engine's
    message for whoever debugs it.
    """

    message: str = "The file is not a valid .xlsx spreadsheet."
    code: str = "SPREADSHEET_INVALID"
    status_code: int = 422


class SheetNotFoundError(InvalidInputError):
    """The workbook has no tab with the requested name or index.

    ``details["sheet"]`` is what was asked for and ``details["available"]``
    lists the tab names the workbook does have, in tab order. Note that a
    tab name keeps its whitespace: a tab shown as ``Setembro`` may be
    called ``"Setembro "``.
    """

    message: str = "The spreadsheet has no such sheet."
    code: str = "SPREADSHEET_SHEET_NOT_FOUND"
    status_code: int = 422


class SpreadsheetRowError(InvalidInputError):
    """One row of a workbook tab did not validate against the target model.

    The same contract as :class:`GoogleSheetRowError` (which is a subclass,
    so ``except SpreadsheetRowError`` covers both readers):
    ``details["row"]`` is the row number the spreadsheet shows -- header =
    1 -- and ``details["errors"]`` is Pydantic's error list without the
    ``url`` and ``ctx`` keys. ``details["sheet"]`` names the tab.
    """

    message: str = "A row of the spreadsheet failed validation."
    code: str = "SPREADSHEET_ROW_INVALID"
    status_code: int = 422


class SpreadsheetTooLargeError(PayloadTooLargeError):
    """The workbook is past one of the limits the readers enforce.

    Raised before the work the limit protects: the decompressed size and
    the compression ratio are read from the ZIP's central directory before
    ``openpyxl`` opens the file, the row limit trips on the first row past
    it, and the download limit stops the transfer as soon as the body
    passes it. Nothing is truncated: a sheet over a limit is refused, never
    read in part.

    ``details["limit"]`` names the limit -- ``"uncompressed_bytes"``,
    ``"compression_ratio"``, ``"rows"`` or ``"download_bytes"`` --,
    ``details["max"]`` its value, and ``details["actual"]`` what was found
    (for ``"rows"`` and ``"download_bytes"``, the count at which reading
    stopped). ``details["member"]`` names the ZIP member for the ratio and
    ``details["sheet"]`` the tab for the row limit (``None`` for a CSV
    export, which carries no tab name).
    """

    message: str = "The spreadsheet is too large to read."
    code: str = "SPREADSHEET_TOO_LARGE"
    status_code: int = 413


class GoogleSheetAccessError(TempestError):
    """The export URL did not answer with the requested document.

    Covers every way a readable sheet fails to come back: a link to a sheet
    that does not exist, a ``gid`` that names no tab, a sheet not shared
    as *Anyone with the link*, an upstream outage. Google answers those
    with an HTML page rather than a distinct status, so the class does not
    try to tell them apart -- ``details`` carries the ``status_code`` and
    ``content_type`` that were actually received, for whoever debugs it.

    The status is ``502``: from the point of view of the API that calls
    the reader, an upstream refused to hand over the data.
    """

    message: str = (
        "The Google Sheet could not be downloaded. Check the link and share "
        "the sheet as 'Anyone with the link'."
    )
    code: str = "GOOGLE_SHEET_UNAVAILABLE"
    status_code: int = 502


class GoogleSheetRowError(SpreadsheetRowError):
    """One row of the sheet did not validate against the target model.

    ``details["row"]`` is the row number as the spreadsheet shows it -- the
    header is row 1, so the first data row is row 2 -- and
    ``details["errors"]`` is Pydantic's error list for that row, without
    the ``url`` and ``ctx`` keys (``ctx`` may hold the raised exception,
    which does not serialize to JSON).

    A subclass of :class:`SpreadsheetRowError`, so
    ``except SpreadsheetRowError`` covers the CSV and the ``.xlsx``
    readers alike.
    """

    message: str = "A row of the Google Sheet failed validation."
    code: str = "GOOGLE_SHEET_ROW_INVALID"
    status_code: int = 422


__all__: list[str] = [
    "GoogleSheetAccessError",
    "GoogleSheetRowError",
    "InvalidSpreadsheetError",
    "SheetNotFoundError",
    "SpreadsheetRowError",
    "SpreadsheetTooLargeError",
]
