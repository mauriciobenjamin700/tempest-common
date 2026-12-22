---
description: "Framework-free PDF generation and reading: typed templates, WeasyPrint, asset policy, QR codes, pypdf and pdfplumber in lazy extras."
---

# PDF

`tempest_common.pdf` renders PDF documents from typed Pydantic payloads
and Jinja2 templates (via WeasyPrint), and extracts text, pages and
tables from existing PDFs (via `pypdf` or `pdfplumber`).

Imports are lazy (`load_lazy_attribute`): importing `tempest_common.pdf`
loads no submodule and no optional dependency.

| Extra | Dependency | Purpose |
| --- | --- | --- |
| `[pdf]` | `weasyprint>=69.0`, `jinja2>=3.1.6`, `segno>=1.6.6` | HTML-to-PDF rendering and voucher QR codes |
| `[pdf-read]` | `pypdf>=6.21.4` | text-layer extraction (`extract_pdf_text`, `read_pdf_pages`) |
| `[pdf-layout]` | `pdfplumber>=0.11.7` | column and table extraction (`PdfExtractorEnum.LAYOUT`) |

!!! warning "WeasyPrint system libraries"
    WeasyPrint requires Pango and fontconfig from the host; the package list
    per operating system is in
    [WeasyPrint's installation docs](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html).
    The base install and `read_pdf_pages(extractor=PdfExtractorEnum.TEXT)`
    (which only needs `[pdf-read]`) do not need them.

The FastAPI router (`make_pdf_router`, `DocumentListSchema`,
`DocumentRequestSchema`, `PDF_MEDIA_TYPE`, `safe_filename`) stays in
`tempest-fastapi-sdk`.

## Complete example: format values and validate a receipt

This snippet needs neither WeasyPrint nor `pypdf`:

```python
from datetime import date

from tempest_common.pdf import (
    Party,
    ReceiptDocument,
    bundled_document_names,
    format_cents,
    format_document,
    valor_por_extenso,
)

receipt = ReceiptDocument(
    issue_date=date(2026, 8, 13),
    issuer=Party(name="Acme LTDA", document="12345678000195"),
    payer=Party(name="Ana Souza", document="12345678901"),
    amount_cents=125000,
    reference="Consultoria de julho/2026",
)
print(format_cents(receipt.amount_cents))  # R$ 1.250,00
print(valor_por_extenso(receipt.amount_cents))  # mil, duzentos e cinquenta reais
print(format_document("12345678000195"))  # 12.345.678/0001-95
print("receipt" in bundled_document_names())  # True
```

What happened:

1. `ReceiptDocument` validates every field before rendering; amounts are
   always integers in cents.
2. `format_cents`, `valor_por_extenso` and `format_document` are the same
   filters registered on `PdfRenderer`'s Jinja2 environment.
3. The five bundled documents are `contract`, `quote`, `receipt`,
   `report` and `voucher`.

## Complete example: framework-free errors

The four exceptions (`AssetRefused`, `TemplateNotFound`, `PdfDecryptError`
and `PdfExtractError`) always go through [`make_error`](errors.md), so a
web layer can register its own HTTP subclasses without changing this code:

```python
from tempest_common.errors import make_error
from tempest_common.pdf import (
    AssetRefused,
    PdfDecryptError,
    PdfExtractError,
    TemplateNotFound,
    document_schema,
)

try:
    document_schema("nota")
except TemplateNotFound as exc:
    print(exc.status_code, exc.code)  # 404 PDF_TEMPLATE_NOT_FOUND

for cls in (AssetRefused, PdfDecryptError, PdfExtractError):
    err = make_error(cls)
    print(err.status_code, err.code)
```

## Complete example: asset policy

By default, `AssetPolicy()` denies every fetch (`file://`, `http://`,
`https://`) and allows only `data:` URIs. Each render inside
`PdfRenderer` uses a `for_render()` copy so concurrent renders never mix
refusals.

```python
from tempest_common.pdf import AssetPolicy, AssetRefused

policy = AssetPolicy()
try:
    policy.resolve_local_path("file:///etc/passwd")
except AssetRefused as exc:
    print(exc.code)  # PDF_ASSET_REFUSED
print(len(policy.take_refusals()))  # 1
```

!!! warning "Fields written into the stylesheet"
    Jinja escapes HTML, not CSS: inside `<style>`, `}` and `;` pass through
    and close the rule. So every document field written into CSS is
    shape-constrained — `Branding.accent_color`, `page_size`, `margin` and
    `VoucherDocument.height` (`^[A-Za-z0-9 .%]{1,40}$`: `99mm`, `4in`,
    `50%`). A `height` carrying `}` or `url(` fails validation before it
    reaches the renderer. With `allow_remote=True`, `max_bytes` holds for
    `http(s)://` too: the body is read up to one byte past the cap and
    refused with `AssetRefused`.

## Recap

- `tempest_common.pdf` is lazy: importing it requires no WeasyPrint,
  Jinja2, `segno`, `pypdf` or `pdfplumber`.
- Use `PdfRenderer.render_document(...)` with `[pdf]` to generate PDFs.
- Use `extract_pdf_text` / `read_pdf_pages` with `[pdf-read]` or
  `[pdf-layout]` to read text and tables.
- Errors go through `make_error`: `AssetRefused` (422), `TemplateNotFound`
  (404), `PdfDecryptError` (400) and `PdfExtractError` (422).
