---
description: "Geração e leitura de PDF sem framework: templates tipados, WeasyPrint, política de recursos, QR code, pypdf e pdfplumber em extras lazy."
---

# PDF

`tempest_common.pdf` gera documentos PDF a partir de payloads Pydantic
tipados e templates Jinja2 (via WeasyPrint), e extrai texto, páginas e
tabelas de PDFs existentes (via `pypdf` ou `pdfplumber`).

Os imports são *lazy* (`load_lazy_attribute`): importar
`tempest_common.pdf` não carrega nenhum submódulo nem dependência opcional.

| Extra | Dependência | Para quê |
| --- | --- | --- |
| `[pdf]` | `weasyprint>=69.0`, `jinja2>=3.1.6`, `segno>=1.6.6` | renderização HTML→PDF e QR code do voucher |
| `[pdf-read]` | `pypdf>=6.21.4` | extração de camada de texto (`extract_pdf_text`, `read_pdf_pages`) |
| `[pdf-layout]` | `pdfplumber>=0.11.7` | extração de colunas e tabelas (`PdfExtractorEnum.LAYOUT`) |

!!! warning "Bibliotecas de sistema do WeasyPrint"
    O WeasyPrint exige Pango e fontconfig do sistema; a lista de pacotes por
    sistema operacional está na
    [documentação de instalação do WeasyPrint](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html).
    A instalação base e o `read_pdf_pages(extractor=PdfExtractorEnum.TEXT)`
    (que só precisa do `[pdf-read]`) não precisam deles.

O router FastAPI (`make_pdf_router`, `DocumentListSchema`,
`DocumentRequestSchema`, `PDF_MEDIA_TYPE`, `safe_filename`) fica no
`tempest-fastapi-sdk`.

## Exemplo completo: formatar valores e validar um recibo

Este trecho não exige WeasyPrint nem `pypdf`:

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

O que aconteceu:

1. `ReceiptDocument` valida os campos antes de qualquer renderização; o
   valor é sempre inteiro em centavos.
2. `format_cents`, `valor_por_extenso` e `format_document` são os mesmos
   filtros registrados no ambiente Jinja2 do `PdfRenderer`.
3. Os cinco documentos embutidos são `contract`, `quote`, `receipt`,
   `report` e `voucher`.

## Exemplo completo: erros sem framework

As quatro exceções (`AssetRefused`, `TemplateNotFound`, `PdfDecryptError`
e `PdfExtractError`) saem sempre de [`make_error`](errors.md), então uma
camada web pode registrar subclasses HTTP próprias sem alterar o código:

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

## Exemplo completo: política de recursos

Por padrão, `AssetPolicy()` bloqueia qualquer fetch (`file://`, `http://`,
`https://`) e permite apenas URIs `data:`. Cada renderização em
`PdfRenderer` usa uma cópia `for_render()` para não misturar recusas entre
requisições concorrentes.

```python
from tempest_common.pdf import AssetPolicy, AssetRefused

policy = AssetPolicy()
try:
    policy.resolve_local_path("file:///etc/passwd")
except AssetRefused as exc:
    print(exc.code)  # PDF_ASSET_REFUSED
print(len(policy.take_refusals()))  # 1
```

!!! warning "Campos que vão para a folha de estilo"
    O Jinja escapa HTML, não CSS: dentro de `<style>`, `}` e `;` passam e
    fecham a regra. Por isso todo campo de documento escrito em CSS tem
    formato restrito — `Branding.accent_color`, `page_size`, `margin` e
    `VoucherDocument.height` (`^[A-Za-z0-9 .%]{1,40}$`: `99mm`, `4in`,
    `50%`). Um `height` com `}` ou `url(` falha na validação, antes de
    chegar ao renderizador. Com `allow_remote=True`, `max_bytes` vale também
    para `http(s)://`: o corpo é lido até um byte além do teto e recusado
    com `AssetRefused`.

## Recapitulando

- `tempest_common.pdf` é lazy: importar o pacote não exige WeasyPrint,
  Jinja2, `segno`, `pypdf` nem `pdfplumber`.
- Use `PdfRenderer.render_document(...)` com `[pdf]` para gerar PDFs.
- Use `extract_pdf_text` / `read_pdf_pages` com `[pdf-read]` ou
  `[pdf-layout]` para ler texto e tabelas.
- Erros passam por `make_error`: `AssetRefused` (422), `TemplateNotFound`
  (404), `PdfDecryptError` (400) e `PdfExtractError` (422).
