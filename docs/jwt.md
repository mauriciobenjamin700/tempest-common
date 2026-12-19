---
description: "JWT: JWTUtils (PyJWT, extra [jwt]) assina e confere tokens com iat/exp automáticos e iss opcional; recusa com InvalidTokenError ou ExpiredTokenError (401)."
---

# JWT

`JWTUtils` assina e confere JWT com um segredo compartilhado (`HS256` por
padrão) ou uma chave privada (`RS256`, `ES256`). Todo token sai com `iat`
e `exp`; com `issuer=`, também com `iss`, e `decode` recusa token de outro
emissor.

## Instalação

```bash
uv add "tempest-common[jwt]"
```

Sem o extra, `import tempest_common.security` funciona; `JWTUtils(...)`
levanta `ImportError` citando `tempest-common[jwt]` e
`tempest-fastapi-sdk[auth]`.

## Exemplo completo

```python
from datetime import timedelta
from typing import Any

from tempest_common.errors import UnauthorizedError
from tempest_common.security import ExpiredTokenError, InvalidTokenError, JWTUtils

tokens: JWTUtils = JWTUtils("chave-com-pelo-menos-32-bytes!!!!", issuer="tempest")

token: str = tokens.encode({"sub": "user-42"}, ttl=timedelta(minutes=15))
claims: dict[str, Any] = tokens.decode(token)
print(claims["sub"], claims["iss"])  # user-42 tempest
print(claims["exp"] - claims["iat"])  # 900

expired: str = tokens.encode({"sub": "user-42"}, ttl=timedelta(0))
try:
    tokens.decode(expired)
except ExpiredTokenError as exc:
    print(exc.code, exc.status_code)  # TOKEN_EXPIRED 401

other: JWTUtils = JWTUtils("outra-chave-com-32-bytes-ou-mais!", issuer="tempest")
try:
    other.decode(token)
except InvalidTokenError as exc:
    print(exc.code, isinstance(exc, UnauthorizedError))  # INVALID_TOKEN True

print(tokens.decode_or_none("lixo"))  # None
```

## As duas recusas

| Classe | Quando | `code` |
| --- | --- | --- |
| `ExpiredTokenError` | o `exp` passou | `TOKEN_EXPIRED` |
| `InvalidTokenError` | todo o resto: assinatura, emissor, claim faltando, token malformado | `INVALID_TOKEN` |

As duas são `UnauthorizedError` (`401`), e uma não é subclasse da outra:
pegue as duas para tratar toda recusa igual. `decode_or_none` faz isso e
devolve `None`, para a rota que rebaixa o usuário a anônimo. Os erros saem
por `make_error`, então a camada web que registra as suas classes recebe as
dela (veja [Erros](errors.md)).

`ttl=timedelta(0)` é um valor de verdade, não "use o padrão": o token sai
com `exp == iat` e já nasce vencido.

!!! tip "Segredo de 32 bytes"
    O PyJWT avisa (`InsecureKeyLengthWarning`) quando a chave HMAC de
    `HS256` tem menos de 32 bytes.

## Recapitulando

- `JWTUtils(secret, issuer=...)` no extra `[jwt]`.
- `encode(payload, ttl=...)` põe `iat`/`exp` (e `iss`).
- `decode` levanta `ExpiredTokenError` ou `InvalidTokenError`;
  `decode_or_none` devolve `None`.
