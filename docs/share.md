---
description: "Prévia de link sem framework: página Open Graph escapada, card PNG 1200x630, QR Code com logo e moldura para compartilhar, no extra [image]."
---

# Compartilhamento e QR Code

Quando alguém cola um link no WhatsApp, no Telegram, no Instagram ou no X, a
rede busca aquela URL e monta a prévia (imagem, título e descrição) a partir
das tags **Open Graph** do HTML que voltou. O robô dessas redes **não executa
JavaScript**, então quem responde o link precisa devolver o HTML já com as
tags.

`tempest_common.share` tem as quatro peças disso, sem framework:

| Peça | O que faz |
| --- | --- |
| `render_share_page` | escreve o HTML com as tags de um `SharePreviewSchema` |
| `ShareCardRenderer` | desenha o card 1200×630 que a prévia mostra |
| `render_qr` | gera o PNG de um QR Code com o logo no centro |
| `ShareFrameRenderer` | desenha a imagem que a pessoa posta, com o QR dentro |

!!! info "Extra necessário"
    ```bash
    uv add "tempest-common[image]"
    ```
    Traz `pillow` e `segno`. A página (`render_share_page` e os schemas)
    funciona na base. O card e a moldura escrevem texto, então precisam também
    de uma fonte TrueType na máquina: veja
    [Fonte no servidor](#fonte-no-servidor).

O router FastAPI (`make_share_router`, `ShareResolver`, `PNG_MEDIA_TYPE`), que
serve a página e o card por item, com `ETag` e `304`, fica no
`tempest-fastapi-sdk`.

## Exemplo completo: a página do item

```python
from tempest_common.share import SharePreviewSchema, render_share_page

preview: SharePreviewSchema = SharePreviewSchema(
    title="Carona Teresina → Fortaleza",
    description="Sexta, 18h · reserve sua vaga no app",
    redirect_url="https://app.example.com/caronas/42",
)
page: str = render_share_page(
    preview,
    url="https://api.example.com/s/42",
    image_url="https://api.example.com/s/42/og.png",
    image_width=1200,
    image_height=630,
    site_name="BusCar",
    locale="pt_BR",
    link_text="Abrir no app",
)
tags: list[str] = [line.strip() for line in page.splitlines() if "<meta" in line]
print(tags[2])  # <meta property="og:type" content="website">
print(tags[3])  # <meta property="og:title" content="Carona Teresina → Fortaleza">
print('<html lang="pt">' in page)  # True
```

Pedaço por pedaço:

- **`redirect_url`** é para onde vai a **pessoa** que clica no link. A página
  leva o navegador até lá com `<meta http-equiv="refresh">` e mostra um link
  visível (`link_text`) para quando o refresh estiver bloqueado.
- **`url`** vira `og:url` e `<link rel=canonical>`. Passe a URL pública da
  página, vinda da sua configuração; atrás de um proxy reverso, o endereço que
  a requisição mostra é o interno.
- **`image_url`** precisa ser absoluta e pública. Com `None`, a página sai sem
  imagem e `twitter:card` vira `summary`.

### O que é escapado, e o que é recusado

Todo valor que entra no HTML passa por `html.escape(..., quote=True)`. Escapar
não basta para URL: `javascript:alert(1)` continua executável dentro de `href`
mesmo escapada. Por isso `redirect_url`, `canonical_url` e `image_url` do
schema só aceitam URL **absoluta** `http`/`https`:

```python
from pydantic import ValidationError

from tempest_common.share import SharePreviewSchema, render_share_page

hostile: SharePreviewSchema = SharePreviewSchema(
    title='"><script>alert(1)</script>',
    description="x",
    redirect_url="https://app.example.com",
)
page: str = render_share_page(hostile, url="https://a.example.com/s/1", image_url=None)
print("<script>" in page)  # False

for url in ("javascript:alert(1)", "/caminho", "//host/x"):
    try:
        SharePreviewSchema(title="x", description="x", redirect_url=url)
    except ValidationError as error:
        print(error.errors()[0]["type"])  # value_error
```

!!! warning "`url=` e `image_url=` da função não passam pelo schema"
    `render_share_page` escapa os dois, mas não confere o esquema: eles vêm da
    sua configuração, não do usuário. Se vierem de fora, valide antes com
    `require_absolute_http_url`, que é a checagem que os schemas usam.

## Exemplo completo: o card PNG

```python
from tempest_common.share import (
    ShareCardLineSchema,
    ShareCardRenderer,
    ShareCardSchema,
)

renderer: ShareCardRenderer = ShareCardRenderer(
    background=("#0b3d91", "#061f4a"),
    accent_color="#ffd166",
)
png: bytes = renderer.render(
    ShareCardSchema(
        brand="BusCar",
        kicker="Carona disponível",
        title="Teresina → Fortaleza",
        lines=[
            ShareCardLineSchema(icon="→", text="Paradas: Piripiri · Sobral"),
            ShareCardLineSchema(icon="★", text="Sexta, 21/11 às 18h"),
        ],
        chips=["R$ 80 por vaga", "3 vagas"],
        footer="Motorista: Ana Souza (4,9)",
    )
)
print(png[:4])  # b'\x89PNG'
```

![Card de compartilhamento 1200x630 com marca, rota, paradas, horário, etiquetas de preço e vagas e o nome do motorista](assets/share-card.png)

O layout, de cima para baixo:

| Campo | Onde | Quando não cabe |
| --- | --- | --- |
| `brand` | topo, cor de destaque | a fonte diminui, depois o texto é cortado com `…` |
| `kicker` | abaixo da marca, cor suave | a fonte diminui, depois o texto é cortado |
| `title` | negrito, de 72 px a 48 px numa linha | a fonte diminui até 48 px; se ainda não couber, quebra em duas linhas a 56 px, depois corta |
| `lines` | ícone na cor de destaque + texto | a linha que não cabe acima das etiquetas é descartada |
| `chips` | etiquetas arredondadas | a etiqueta que passaria da margem é descartada |
| `footer` | rodapé, cor suave | a fonte diminui, depois o texto é cortado |

Todo texto fica numa linha só: quebra de linha e espaço repetido viram um
espaço. Nenhum texto sai da margem —
`tests/share/test_card.py::TestRender::test_long_text_stays_inside_margins`
fixa isso com 80 palavras em todos os campos.

O renderizador aceita qualquer cor que o Pillow entenda (`"#0b3d91"`,
`"rgb(11, 61, 145)"`, `"navy"`) e um `logo` (`bytes` ou `Path`), desenhado no
canto superior direito. Cor inválida, logo que não é imagem e fonte ausente
dão erro **na construção**, no boot, e não no primeiro compartilhamento.

!!! tip "O ícone é um caractere da fonte"
    `icon` é desenhado com a mesma fonte do card. `→`, `★`, `✓` e `·` existem
    no DejaVu. Emoji colorido não existe, e sai como quadradinho.

`renderer.fingerprint` é o hash das cores, das fontes e do logo, e
`card_etag(renderer, version, item_id)` monta com ele a `ETag` fraca do card:
trocar a cor da marca invalida todos os cards guardados em cache.

## Exemplo completo: QR Code com logo

O logo cobre módulos do QR. Quem compensa isso é a correção de erro: o nível
`H` recupera até 30% do símbolo. `render_qr` gera sempre no nível `H`, nunca
Micro QR, e cola o logo num quadro branco.

```python
import io

from PIL import Image

from tempest_common.share import MAX_QR_LOGO_FRACTION, render_qr

buffer: io.BytesIO = io.BytesIO()
Image.new("RGB", (400, 400), "#0b3d91").save(buffer, "PNG")

png: bytes = render_qr("https://app.example.com/s/42", logo=buffer.getvalue())
print(png[:4])  # b'\x89PNG'
print(MAX_QR_LOGO_FRACTION)  # 0.35

try:
    render_qr("https://app.example.com/s/42", logo=buffer.getvalue(), logo_fraction=0.4)
except ValueError as error:
    print(error)  # logo_fraction must be in (0, 0.35], got 0.4
```

![QR Code preto e branco com um quadrado azul arredondado e a letra B amarela no centro](assets/qr-logo.png)

`scale` é a quantidade de pixels por módulo: para impressão grande, aumente
`scale` em vez de ampliar o PNG pronto. `border` é a margem branca em módulos,
e 4 é o que a norma pede.

### Quanto logo cabe

O teto saiu de medição com `segno` 1.6.6 e `zxing-cpp` 3.1.1: `scale=10`, logo
quadrado e opaco, um link de 30 caracteres (versão 4 do QR) e um de 64 (versão
7). "Degradada" é a imagem reduzida e borrada em quatro combinações, imitando
uma foto de câmera:

| Lado do logo (fração do QR) | Link de 30 car.: limpa / degradada | Link de 64 car.: limpa / degradada |
| --- | --- | --- |
| 20% a 35% | lê / 4 de 4 | lê / 4 de 4 |
| 40% | falha / 0 de 4 | lê / 2 de 4 |
| 45% | falha / 0 de 4 | falha / 0 de 4 |

Por isso o padrão é `DEFAULT_QR_LOGO_FRACTION = 0.25` e o teto,
`MAX_QR_LOGO_FRACTION = 0.35`, o último valor que leu em todos os casos.
`tests/share/test_qr.py` decodifica o QR no padrão e no teto, nos dois links, e
confirma que 40% deixa de ler o link curto.

!!! warning "A medição é de leitor, não de câmera"
    A tabela foi medida decodificando a imagem com `zxing-cpp`, não apontando
    um celular. Antes de imprimir em lote, teste o QR final com duas ou três
    câmeras diferentes.

!!! note "`render_qr` ou `qr_data_uri`?"
    [`tempest_common.pdf`](pdf.md) tem outro gerador, `qr_data_uri`. Os dois
    desenham o mesmo símbolo para o mesmo texto (`tests/share/test_qr.py`
    compara os pixels), e o que muda é a embalagem: `qr_data_uri` devolve uma
    URI `data:` sem logo, na escala e na margem calibradas para o voucher em
    PDF, e só usa o `segno`; `render_qr` devolve bytes PNG, aceita logo e usa o
    Pillow. Vai para um `<img src>` de template: `qr_data_uri`. Vai para uma
    pessoa: `render_qr`.

## Exemplo completo: a moldura para postar

A moldura é a imagem que a pessoa posta no status ou no grupo. Ela leva o
próprio caminho de volta: o QR, para quem vê a imagem noutra tela, e o link
escrito, para quem não consegue escanear.

```python
from tempest_common.share import (
    ShareFrameLayoutEnum,
    ShareFrameRenderer,
    ShareFrameSchema,
)

renderer: ShareFrameRenderer = ShareFrameRenderer(accent_color="#ffd166")
frame: ShareFrameSchema = ShareFrameSchema(
    url="https://app.example.com/s/42",
    title="Ana Souza",
    subtitle="Teresina → Fortaleza · sexta, 18h",
    brand="BusCar",
    caption="Escaneie e reserve sua vaga",
)
for layout in ShareFrameLayoutEnum:
    png: bytes = renderer.render(frame, layout=layout)
    print(layout, png[:4])
```

| Vertical (`STORY`, 1080×1920), para o status | Quadrado (`SQUARE`, 1080×1080), para conversa e grupo |
| --- | --- |
| ![Moldura vertical: logo e BusCar no topo, foto redonda com anel amarelo, nome, trajeto, QR Code com logo num painel branco, link e chamada](assets/share-frame-story.png) | ![Moldura quadrada: logo e BusCar no topo, foto redonda ao lado do nome e do trajeto, QR Code com logo num painel branco, link e chamada](assets/share-frame-square.png) |

- **`ShareFrameRenderer`** recebe os mesmos argumentos do
  `ShareCardRenderer`: cores, `logo`, `font_path`.
- **`photo=`** é a foto da pessoa, em `bytes`, recortada em círculo e com a
  orientação do EXIF aplicada. Sem foto, o círculo leva as iniciais de `title`
  (`"Ana Souza"` vira `AS`). Foto que não abre, ou com mais de
  `MAX_PHOTO_PIXELS`, dá `ValueError`.
- **`show_url=True`** escreve o link sem o `https://` embaixo do QR.

!!! tip "Por que a foto é `bytes`, e não URL"
    Buscar no servidor uma URL que veio do cliente abre caminho para SSRF.
    Leia a foto do seu storage, onde ela já foi validada no upload.

## Fora do event loop

Desenhar é trabalho de CPU, e os renderizadores são síncronos: numa rota
assíncrona, chame com `asyncio.to_thread(renderer.render, card)`. Medido com o
Pillow 13.0.0 num WSL2, média de 50: cerca de 38 ms por card, 14 ms por QR com
logo e 128 ms por moldura vertical com foto e logo.

## Fonte no servidor

Uma imagem `python:3.12-slim` não tem fonte TrueType nenhuma, e sem fonte o
`ShareCardRenderer()` e o `ShareFrameRenderer()` levantam `FileNotFoundError`
na construção. Duas saídas:

- instale a fonte: `apt-get install fonts-dejavu-core` no Debian/Ubuntu;
- ou passe o arquivo em `font_path=` e `bold_font_path=`. Caminho explícito que
  não existe é erro: o renderizador não procura outra fonte no lugar.

O pacote não cai na fonte embutida do Pillow de propósito. Medido no Pillow
13.0.0, ela desenha `ã` e `→` com a mesma caixa de um caractere inexistente
(`U+F0000`): a prévia em português sairia cheia de quadradinhos, sem erro
nenhum. A ordem de busca está em `DEFAULT_FONT_CANDIDATES`.

## Recapitulando

- **`render_share_page`** escreve o HTML com as tags Open Graph e Twitter,
  todas escapadas; **`SharePreviewSchema`** recusa URL que não seja absoluta
  `http`/`https`.
- **`ShareCardRenderer`** desenha o card 1200×630; texto longo diminui, quebra
  ou é cortado, e nunca sai da margem.
- **`render_qr`** gera o QR no nível `H` com o logo em 25% do lado, e recusa
  acima de 35%.
- **`ShareFrameRenderer`** desenha a moldura em `STORY` e `SQUARE`.
- Extra `[image]` (`pillow`, `segno`) e uma fonte TrueType; a página e os
  schemas funcionam na base.
