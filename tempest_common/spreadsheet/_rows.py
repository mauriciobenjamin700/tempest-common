"""Row helpers shared by the spreadsheet readers.

The numbering and validation steps the ``.xlsx`` and Google readers share,
plus re-exports of the four workbook error classes from
:mod:`tempest_common.spreadsheet.errors`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from typing import Any

from pydantic import BaseModel, ValidationError

from tempest_common.errors import TempestError, make_error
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


def _check_limit(name: str, value: float | None) -> None:
    """Reject a limit that is not positive.

    Args:
        name (str): The parameter's name, for the message.
        value (float | None): The limit; ``None`` disables it.

    Raises:
        ValueError: If ``value`` is zero or negative.
    """
    if value is not None and value <= 0:
        raise ValueError(f"{name} must be positive or None, got {value!r}.")


def _is_blank(value: object) -> bool:
    """Tell whether a cell counts as empty.

    ``None`` (an empty ``.xlsx`` cell) and ``""`` (an empty CSV cell) are
    blank; ``0`` and ``False`` are values.

    Args:
        value (object): The cell value.

    Returns:
        bool: ``True`` when the cell is empty.
    """
    return value is None or value == ""


def _number_rows[CellT](
    header: Sequence[str],
    records: Iterable[Sequence[CellT]],
    pad: CellT,
    *,
    max_rows: int | None = None,
    sheet: str | None = None,
) -> list[tuple[int, dict[str, CellT]]]:
    """Key the records under a header row and number them as the sheet does.

    Shared by the CSV and the ``.xlsx`` readers, so both define the edge
    cases the same way: a record blank within the header's width is
    skipped but still counts toward the numbering; a record shorter than
    the header is padded with ``pad``; cells beyond the header's width are
    ignored. Header names are taken verbatim, so an empty header cell is
    the key ``""`` and a repeated name keeps the **last** column's value.

    ``records`` is consumed lazily, so with ``max_rows`` the records after
    the first one over the limit are never read.

    Args:
        header (Sequence[str]): The column names (row 1).
        records (Iterable[Sequence[CellT]]): The rows after the header, in
            order, one per spreadsheet row -- blank ones included.
        pad (CellT): Value for the cells a short record lacks.
        max_rows (int | None): Most data rows (blank ones excluded) to
            accept; ``None`` accepts any number.
        sheet (str | None): The tab's name, reported in the error;
            ``None`` when the source has none (a CSV export).

    Returns:
        list[tuple[int, dict[str, CellT]]]: ``(row_number, row)`` pairs,
        the header being row 1.

    Raises:
        SpreadsheetTooLargeError: On the data row past ``max_rows``, with
            ``details["limit"] == "rows"``.
    """
    width: int = len(header)
    rows: list[tuple[int, dict[str, CellT]]] = []
    for offset, record in enumerate(records):
        cells: list[CellT] = list(record[:width])
        if all(_is_blank(cell) for cell in cells):
            continue
        if max_rows is not None and len(rows) >= max_rows:
            subject: str = "The sheet" if sheet is None else f"Sheet {sheet!r}"
            raise make_error(
                SpreadsheetTooLargeError,
                f"{subject} has more than {max_rows} data rows "
                f"(reading stopped at row {offset + 2}).",
                details={
                    "limit": "rows",
                    "max": max_rows,
                    "actual": len(rows) + 1,
                    "sheet": sheet,
                    "row": offset + 2,
                },
            )
        cells.extend([pad] * (width - len(cells)))
        rows.append((offset + 2, dict(zip(header, cells, strict=True))))
    return rows


def _validate_rows[CellT, ModelT: BaseModel](
    rows: Iterable[tuple[int, dict[str, CellT]]],
    schema: type[ModelT],
    *,
    omit_blank: bool,
    row_error: Callable[[int, list[dict[str, Any]]], TempestError],
) -> list[ModelT]:
    """Validate numbered rows into ``schema``, stopping at the first failure.

    Args:
        rows (Iterable[tuple[int, dict[str, CellT]]]): Output of
            :func:`_number_rows`.
        schema (type[ModelT]): The model each row validates into.
        omit_blank (bool): Drop blank cells (``None`` / ``""``) before
            validating, so a blank cell means *absent*.
        row_error (Callable[[int, list[dict[str, Any]]], TempestError]):
            Builds the exception for a failing row from its number and
            Pydantic's error list.

    Returns:
        list[ModelT]: One instance per row, in order.

    Raises:
        TempestError: Whatever ``row_error`` builds, chained to the
            :class:`pydantic.ValidationError`.
    """
    models: list[ModelT] = []
    for row_number, row in rows:
        payload: dict[str, CellT] = (
            {key: value for key, value in row.items() if not _is_blank(value)}
            if omit_blank
            else row
        )
        try:
            models.append(schema.model_validate(payload))
        except ValidationError as exc:
            errors: list[dict[str, Any]] = [
                dict(error)
                for error in exc.errors(include_url=False, include_context=False)
            ]
            raise row_error(row_number, errors) from exc
    return models


__all__: list[str] = [
    "InvalidSpreadsheetError",
    "SheetNotFoundError",
    "SpreadsheetRowError",
    "SpreadsheetTooLargeError",
]
