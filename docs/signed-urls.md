---
description: "URLs assinadas: sign_path e verify_path, um HMAC-SHA256 sobre caminho e validade, com propósito separando domínios. Só biblioteca padrão."
---

# URLs assinadas

`<img src>`, `<video src>` e um link de download não mandam header
`Authorization`. Quando o arquivo é privado e o frontend só fala com o
backend, a saída é a mesma de uma URL pré-assinada de bucket, apontada para
a própria aplicação: quem já autorizou o usuário devolve
`/files/<chave>?expires=<ts>&signature=<mac>`, e a rota confere a
assinatura antes de servir.

## Instalação

Só biblioteca padrão; nenhum extra.

## Exemplo completo

```python
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, unquote, urlsplit

from tempest_common.errors import ForbiddenError
from tempest_common.security import (
    ExpiredSignedURLError,
    InvalidSignedURLError,
    sign_path,
    verify_path,
)

SECRET: str = "segredo-da-aplicacao"
now: datetime = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)

url: str = sign_path(
    "/api/files/relatório 2026.pdf",
    secret=SECRET,
    expires_in=timedelta(minutes=5),
    purpose="files",
    now=now,
)
print(url.split("?")[0])  # /api/files/relat%C3%B3rio%202026.pdf

parts = urlsplit(url)
query: dict[str, list[str]] = parse_qs(parts.query)
path: str = unquote(parts.path)
expires: int = int(query["expires"][0])
signature: str = query["signature"][0]
print(expires - int(now.timestamp()))  # 300

verify_path(
    path, expires=expires, signature=signature, secret=SECRET, purpose="files", now=now
)
print("ok")  # ok

try:
    verify_path(
        path,
        expires=expires,
        signature=signature,
        secret=SECRET,
        purpose="email-link",
        now=now,
    )
except InvalidSignedURLError as exc:
    print(exc.code, isinstance(exc, ForbiddenError))  # SIGNED_URL_INVALID True

try:
    verify_path(
        path,
        expires=expires,
        signature=signature,
        secret=SECRET,
        purpose="files",
        now=now + timedelta(minutes=5),
    )
except ExpiredSignedURLError as exc:
    print(exc.code, exc.status_code)  # SIGNED_URL_EXPIRED 403
```

## Como a assinatura é feita

- **Separação de domínio.** A chave do MAC é
  `HMAC-SHA256(secret, "tempest-fastapi-sdk.signed-url.v1" NUL purpose)`,
  nunca o segredo cru. Reaproveitar o `JWT_SECRET` é seguro, e uma URL de
  `purpose="files"` não vale para `purpose="email-link"`.
- **O que o MAC cobre.** `expires` e o caminho. Sem `expires` dentro do MAC,
  o cliente estenderia a validade à vontade. O resto da query string não é
  coberto.
- **Comparação** em tempo constante (`hmac.compare_digest`).

O rótulo é o mesmo do `tempest-fastapi-sdk`: uma URL que um pacote assina, o
outro confere.

`verify_path` confere a assinatura **antes** da validade, então um
`expires` adulterado é `InvalidSignedURLError`, nunca
`ExpiredSignedURLError`. As duas são `ForbiddenError` (`403`): uma URL
assinada é uma capacidade, não um login, e nenhuma credencial consertaria.

!!! warning "Assine o caminho decodificado"
    O caminho assinado é o que a rota recebe, **decodificado**.
    `sign_path` codifica para a URL; passe a ele o caminho como a rota vai
    ver, nunca um já codificado.

## Recapitulando

- `sign_path(path, secret=, expires_in=, purpose=)` onde o usuário já foi
  autorizado.
- `verify_path(...)` na rota; `InvalidSignedURLError` ou
  `ExpiredSignedURLError` (`403`), pelo `make_error`.
- `purpose` diferente, assinatura diferente.
