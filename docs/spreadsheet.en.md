---
description: "Framework-free .xlsx and public Google Sheets reading and writing with pt-BR masks, ZIP bomb limits and off-loop async execution."
---

# Spreadsheets

`tempest_common.spreadsheet` writes and reads `.xlsx` files (via
`openpyxl` in the `[spreadsheet]` extra) and reads publicly shared Google
Sheets as CSV (no extra needed) or `.xlsx`.

Imports are lazy (`load_lazy_attribute`): importing
`tempest_common.spreadsheet` does not require `openpyxl`.

- `formats`: Excel number masks pinned to pt-BR by `[$-416]`.
- `styles`: `SheetStyle` and `DEFAULT_SHEET_STYLE` as plain data.
- `writer`: `SheetWriter`, `Column`, `Formula`, `new_workbook` and
  `workbook_to_bytes`.
- `reader`: `read_xlsx`, `read_xlsx_as`, `read_xlsx_sheets` and their
  worker-thread `*_async` variants.
- `google`: `google_sheet_export_url`, `read_google_sheet`,
  `read_google_sheet_as`, `download_google_sheet_xlsx` and
  `read_google_sheet_xlsx`.

## Complete example: read a public Google Sheet (CSV)

The CSV path requires no `openpyxl` -- only `httpx` and the standard
`csv` module. The transport is mocked here so the example runs offline:

```python
import asyncio

import httpx
from pydantic import BaseModel

from tempest_common.spreadsheet import google_sheet_export_url, read_google_sheet_as


class Product(BaseModel):
    item: str
    valor: int | None = None


def handler(request: httpx.Request) -> httpx.Response:
    body = b"item,valor\r\nBota,500\r\nCapacete,\r\n"
    return httpx.Response(200, headers={"content-type": "text/csv"}, content=body)


async def main() -> None:
    link = "https://docs.google.com/spreadsheets/d/abc123/edit#gid=0"
    print(google_sheet_export_url(link))  # https://docs.google.com/spreadsheets/d/abc123/export?format=csv&gid=0
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        products = await read_google_sheet_as(link, Product, client=client)
    print(products[0].item, products[0].valor)  # Bota 500
    print(products[1].item, products[1].valor)  # Capacete None


asyncio.run(main())
```

## Complete example: write and read back an `.xlsx`

With the `[spreadsheet]` extra installed (`openpyxl>=3.1.5`):

```python
from decimal import Decimal

from tempest_common.spreadsheet import (
    BR_CURRENCY_FORMAT,
    Column,
    SheetWriter,
    new_workbook,
    read_xlsx,
    workbook_to_bytes,
)

wb = new_workbook("Orçamento")
writer = SheetWriter(
    wb["Orçamento"],
    columns=[
        Column("item", width=40),
        Column("valor", width=18, number_format=BR_CURRENCY_FORMAT),
    ],
)
writer.header_row()
writer.write_row(["Instalação", Decimal("2930.00")])
data = workbook_to_bytes(wb)
print(read_xlsx(data))  # [{'item': 'Instalação', 'valor': 2930}]
```

`SheetWriter` stores every `str` as text (even when it starts with `=`),
preventing formula injection; wrap intentional formulas in
`Formula("=SUM(...)")`.

## Complete example: framework-free errors

Every exception goes through [`make_error`](errors.md):

```python
from tempest_common.errors import make_error
from tempest_common.spreadsheet import (
    GoogleSheetAccessError,
    GoogleSheetRowError,
    InvalidSpreadsheetError,
    SheetNotFoundError,
    SpreadsheetRowError,
    SpreadsheetTooLargeError,
)

for cls in (
    InvalidSpreadsheetError,
    SheetNotFoundError,
    SpreadsheetRowError,
    SpreadsheetTooLargeError,
    GoogleSheetAccessError,
    GoogleSheetRowError,
):
    err = make_error(cls)
    print(err.status_code, err.code)
```

## Recap

- `tempest_common.spreadsheet` is lazy and separates the CSV path (base)
  from `.xlsx` (the `[spreadsheet]` extra).
- Every reading and validation coroutine (`*_async`, `read_google_sheet*`)
  runs off the event loop via `asyncio.to_thread`.
- `InvalidSpreadsheetError`, `SheetNotFoundError`, `SpreadsheetRowError`
  and `GoogleSheetRowError` are `422`; `SpreadsheetTooLargeError` is
  `413`; `GoogleSheetAccessError` is `502`.
