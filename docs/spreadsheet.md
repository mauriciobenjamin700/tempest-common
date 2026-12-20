---
description: "Leitura e escrita de planilhas .xlsx e Google Sheets públicos sem framework, com formatos pt-BR, limites contra ZIP bomb e execução fora do loop."
---

# Planilhas

`tempest_common.spreadsheet` escreve e lê arquivos `.xlsx` (via `openpyxl`,
no extra `[spreadsheet]`) e lê planilhas públicas do Google Sheets como
CSV (sem extra nenhum) ou `.xlsx`.

Os imports são *lazy* (`load_lazy_attribute`): importar
`tempest_common.spreadsheet` não exige `openpyxl`.

- `formats`: máscaras de número fixadas em pt-BR pelo código `[$-416]`.
- `styles`: `SheetStyle` e `DEFAULT_SHEET_STYLE` como dados puros.
- `writer`: `SheetWriter`, `Column`, `Formula`, `new_workbook` e
  `workbook_to_bytes`.
- `reader`: `read_xlsx`, `read_xlsx_as`, `read_xlsx_sheets` e as
  variantes `*_async` em worker thread.
- `google`: `google_sheet_export_url`, `read_google_sheet`,
  `read_google_sheet_as`, `download_google_sheet_xlsx` e
  `read_google_sheet_xlsx`.

## Exemplo completo: ler um Google Sheet público (CSV)

O caminho CSV não exige `openpyxl` — usa só `httpx` e o módulo `csv` da
stdlib. Aqui o transporte é simulado para rodar offline:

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

## Exemplo completo: escrever e reler um `.xlsx`

Com o extra `[spreadsheet]` instalado (`openpyxl>=3.1.5`):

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

O `SheetWriter` grava qualquer `str` como texto (mesmo começando com `=`),
evitando injeção de fórmula; para gravar fórmula real, envolva em
`Formula("=SUM(...)")`.

## Exemplo completo: erros sem framework

Todas as exceções saem de [`make_error`](errors.md):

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

## Recapitulando

- `tempest_common.spreadsheet` é lazy e separa o caminho CSV (base) do
  `.xlsx` (extra `[spreadsheet]`).
- As corrotinas de leitura e validação (`*_async`, `read_google_sheet*`)
  rodam fora do event loop via `asyncio.to_thread`.
- `InvalidSpreadsheetError`, `SheetNotFoundError`, `SpreadsheetRowError`
  e `GoogleSheetRowError` são `422`; `SpreadsheetTooLargeError` é `413`;
  `GoogleSheetAccessError` é `502`.
