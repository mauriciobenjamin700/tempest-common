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

## Chave que chega depois: `DeferredJWTUtils`

O router de login captura a instância enquanto a aplicação é montada, antes
de o banco ou o cofre que guarda a chave poder ser lido. `DeferredJWTUtils`
é um `JWTUtils` sem chave até o `bind`:

```python
import asyncio

from tempest_common.security import DeferredJWTUtils, JWTUtils

tokens: DeferredJWTUtils = DeferredJWTUtils(issuer="tempest")
captured_by_the_router: JWTUtils = tokens

print(captured_by_the_router.decode_or_none("qualquer.coisa.aqui"))  # None
try:
    captured_by_the_router.encode({"sub": "user-42"})
except RuntimeError as error:
    print(type(error).__name__)  # RuntimeError


async def load_signing_key() -> str:
    return "chave-lida-do-banco-ou-do-cofre!!"


async def startup() -> None:
    tokens.bind(await load_signing_key())


asyncio.run(startup())
token: str = captured_by_the_router.encode({"sub": "user-42"})
print(captured_by_the_router.decode(token)["sub"], tokens.is_bound)  # user-42 True
```

- Antes do `bind`, nenhum token é emitido nem aceito: `encode` e `decode`
  levantam `RuntimeError`, e `decode_or_none` devolve `None`.
- `bind` recusa chave vazia com `ValueError`. Se a chave não puder ser lida,
  deixe a exceção parar o boot.
- Um segundo `bind` troca a chave: os tokens assinados com a anterior deixam
  de valer.

## Para que o token serve: `typ`

O mesmo segredo assina o token de acesso, o de refresh e o intermediário do
MFA. Os três verificam igual, então o token precisa dizer o que é. Carimbe
`typ` ao emitir e confira com `token_type_allowed` antes de confiar:

```python
from typing import Any

from tempest_common.security import (
    ACCESS_TOKEN_TYPE,
    REFRESH_TOKEN_TYPE,
    JWTUtils,
    token_type_allowed,
)

tokens: JWTUtils = JWTUtils("chave-com-pelo-menos-32-bytes!!!!")
refresh: str = tokens.encode({"sub": "user-42", "typ": REFRESH_TOKEN_TYPE})
claims: dict[str, Any] = tokens.decode(refresh)

print(token_type_allowed(claims, [ACCESS_TOKEN_TYPE]))  # False
print(token_type_allowed(claims, [REFRESH_TOKEN_TYPE]))  # True
print(token_type_allowed({"sub": "user-42"}, [ACCESS_TOKEN_TYPE]))  # True
print(token_type_allowed({"sub": "user-42"}, [ACCESS_TOKEN_TYPE], strict=True))  # False
```

!!! warning "Sem `typ`, o padrão aceita"
    O token emitido antes de `typ` existir passa, para uma atualização não
    derrubar toda sessão aberta. Num serviço novo, ou depois da janela de
    migração, passe `strict=True`.

Sem `typ`, o tipo é lido também dos claims `type` e `token_type`
(`legacy_claims=` troca a lista) e de `purpose`: um token
`{"purpose": "password_reset"}` só passa onde `"password_reset"` estiver
listado.

## Como e por quem: `amr` e `act`

```python
from tempest_common.security import MFA_AMR, token_actor, token_amr

session: dict[str, object] = {"sub": "user-42", "amr": list(MFA_AMR)}
print(token_amr(session))  # ('pwd', 'otp')
print(token_amr({"sub": "user-42"}))  # None

impersonated: dict[str, object] = {"sub": "user-42", "act": {"sub": "operador-7"}}
print(token_actor(impersonated))  # operador-7
print(token_actor(session))  # None
```

- `token_amr` devolve como a sessão foi autenticada (RFC 8176). `None` é
  "nenhum segundo fator provado".
- `token_actor` devolve quem age por trás do token (RFC 8693). Um `act`
  malformado vira `"unknown"`, nunca `None`: delegação quebrada não passa
  por sessão do próprio usuário.

## Fechar a conexão no `exp`

Um WebSocket só autentica no handshake. `token_deadline` lê o `exp` do token
que você **já aceitou** e devolve o instante no relógio do event loop:

```python
import asyncio
from datetime import timedelta

from tempest_common.security import JWTUtils, token_deadline


async def serve(token: str) -> str:
    try:
        async with asyncio.timeout_at(token_deadline(token)):
            await asyncio.sleep(3600)
    except TimeoutError:
        return "fecha com 4401"
    return "o cliente saiu"


tokens: JWTUtils = JWTUtils("chave-com-pelo-menos-32-bytes!!!!")
print(asyncio.run(serve(tokens.encode({"sub": "u"}, ttl=timedelta(seconds=0)))))  # fecha com 4401
```

!!! danger "Não é verificação"
    `token_deadline` e `unverified_jwt_expiry` leem o `exp` **sem conferir a
    assinatura**. Chame só depois de `decode` ter aceitado o token. Token
    opaco e convidado (`None`) devolvem `None`: sem prazo.

## Recapitulando

- `JWTUtils(secret, issuer=...)` no extra `[jwt]`; `DeferredJWTUtils` quando a
  chave só chega no boot.
- `encode(payload, ttl=...)` põe `iat`/`exp` (e `iss`).
- `decode` levanta `ExpiredTokenError` ou `InvalidTokenError`;
  `decode_or_none` devolve `None`.
- `token_type_allowed` diz para que o token serve; `token_amr` e
  `token_actor`, como e por quem.
- `token_deadline` fecha a conexão no `exp` do token aceito.
