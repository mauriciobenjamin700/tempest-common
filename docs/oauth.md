---
description: "Login com Google, GitHub ou qualquer OIDC sem framework web: GoogleOAuthClient, GitHubOAuthClient, OIDCProvider e a verificação offline do token do realm com OIDCTokenVerifier."
---

# OAuth e OIDC

"Entrar com Google" tem três passos com o provedor: mandar o usuário para
ele, trocar o `code` que volta por tokens, e descobrir quem é a pessoa. Os
clients desta página fazem os três e terminam na mesma identidade,
`OAuthUser`. Gravar o usuário, emitir a sua sessão e escrever o cookie é
decisão do seu serviço; no FastAPI, o `make_auth_router` do
[tempest-fastapi-sdk](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/)
faz isso em cima destes clients.

## Instalação

Os clients só usam o `httpx`, que já vem na instalação base. Só o
`OIDCTokenVerifier` pede o extra:

```bash
uv add "tempest-common[oauth]"  # PyJWT + cryptography, para o OIDCTokenVerifier
```

## Mandar o usuário para o provedor

```python
from urllib.parse import parse_qs, urlsplit

from tempest_common.security.oauth import GoogleOAuthClient, generate_oauth_state

google: GoogleOAuthClient = GoogleOAuthClient(
    client_id="123.apps.googleusercontent.com",
    client_secret="segredo-do-console",
    redirect_uri="https://api.exemplo.com/auth/google/callback",
)

state: str = generate_oauth_state()
url: str = google.build_authorize_url(state=state, prompt="select_account")

query: dict[str, list[str]] = parse_qs(urlsplit(url).query)
print(urlsplit(url).hostname)  # accounts.google.com
print(query["scope"])  # ['openid email profile']
print(query["state"] == [state])  # True
```

Guarde o `state` num cookie `HttpOnly` antes de redirecionar.

## Receber o usuário de volta

```python
import asyncio

import httpx

from tempest_common.http import HTTPClient
from tempest_common.security import constant_time_equal
from tempest_common.security.oauth import GitHubOAuthClient, OAuthTokens, OAuthUser


async def callback(
    github: GitHubOAuthClient, code: str, state: str, cookie: str
) -> OAuthUser | None:
    if not constant_time_equal(state, cookie):
        return None
    tokens: OAuthTokens = await github.exchange_code(code)
    return await github.fetch_user(tokens)


def fake_github(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/login/oauth/access_token":
        return httpx.Response(200, json={"access_token": "gho_x"})
    if request.url.path == "/user/emails":
        entry = {"email": "ana@example.com", "primary": True, "verified": True}
        return httpx.Response(200, json=[entry])
    return httpx.Response(200, json={"id": 42, "login": "ana", "email": None})


github: GitHubOAuthClient = GitHubOAuthClient(
    client_id="id",
    client_secret="segredo",
    redirect_uri="https://api.exemplo.com/auth/github/callback",
    http_client=HTTPClient(transport=httpx.MockTransport(fake_github)),
)

user: OAuthUser | None = asyncio.run(callback(github, "CODE", "st", "st"))
assert user is not None
print(user.provider, user.subject)  # github 42
print(user.email, user.email_verified)  # ana@example.com True
print(asyncio.run(callback(github, "CODE", "st", "outro")))  # None
```

O `fake_github` troca a rede pelo `MockTransport` do `httpx`; em produção,
tire o `http_client` e nada mais muda.

!!! danger "Três conferências que são suas"
    - Compare o `state` do callback com o do cookie. Sem isso, qualquer
      página faz o usuário entrar na conta de outra pessoa.
    - Só ligue a uma conta existente por e-mail quando
      `email_verified is True`. `None` é "o provedor não disse".
    - A chave do usuário é o par `(provider, subject)`, nunca o e-mail, que
      muda de dono.

## Token que o cliente já tem

Um aplicativo móvel faz o login sozinho e entrega o `access_token` pronto. O
`fetch_user` diz **de quem** é o token, não **para quem** ele foi emitido: um
token que a vítima deu a outro aplicativo também responde o perfil dela.
Chame `verify_token_audience` antes:

```python
import asyncio

import httpx

from tempest_common.http import HTTPClient
from tempest_common.security.oauth import (
    GoogleOAuthClient,
    OAuthTokenAudienceMismatchError,
    OAuthTokens,
)


def google_with(audience: str) -> GoogleOAuthClient:
    answer = httpx.MockTransport(lambda _: httpx.Response(200, json={"aud": audience}))
    return GoogleOAuthClient(
        client_id="web-id",
        client_secret="segredo",
        redirect_uri="https://api.exemplo.com/auth/google/callback",
        extra_audiences=["android-id"],
        http_client=HTTPClient(transport=answer),
    )


presented: OAuthTokens = OAuthTokens(access_token="ya29.x", token_type="Bearer")
print(asyncio.run(google_with("android-id").verify_token_audience(presented)))  # None

try:
    asyncio.run(google_with("outro-app").verify_token_audience(presented))
except OAuthTokenAudienceMismatchError as error:
    print(error.status_code, error.code)  # 401 OAUTH_TOKEN_AUDIENCE_MISMATCH
```

`extra_audiences` lista os outros client ids do **mesmo** aplicativo (Android,
iOS). Cada valor ali é um aplicativo que pode logar pessoas no seu serviço.

## Qualquer OIDC: `OIDCProvider`

Passe os endereços do documento de discovery do IdP
(`<issuer>/.well-known/openid-configuration`). Para conferir de quem é um
token, há três caminhos:

| Opção | O que faz | Custo |
| --- | --- | --- |
| `token_verifier=` | confere a assinatura offline com `OIDCTokenVerifier` | nenhuma chamada por login |
| `introspection_url=` | `POST` da RFC 7662, autenticado com o client | uma chamada |
| `tokeninfo_url=` | `GET ?access_token=` | uma chamada, com o token na URL e no log `INFO` do `httpx` |

Sem nenhum dos três, `verify_token_audience` recusa com
`OAuthAudienceUnverifiableError` (`501`): aceitar sem conferir seria pior.

## Verificar o token offline: `OIDCTokenVerifier`

O realm assina o token com a chave privada dele e publica a pública num JWK
Set. O verificador baixa esse conjunto uma vez, guarda em cache e confere
cada token sem ir ao IdP:

```python
import asyncio
import json
import time

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from tempest_common.http import HTTPClient
from tempest_common.security.oauth import OAuthTokenRejectedError, OIDCTokenVerifier

ISSUER: str = "https://id.exemplo.com/realms/app"
realm_key: rsa.RSAPrivateKey = rsa.generate_private_key(65537, 2048)
public: dict[str, str] = json.loads(RSAAlgorithm.to_jwk(realm_key.public_key()))
jwks: dict[str, object] = {"keys": [{**public, "kid": "k1", "use": "sig"}]}

verifier: OIDCTokenVerifier = OIDCTokenVerifier(
    ISSUER,
    f"{ISSUER}/protocol/openid-connect/certs",
    http_client=HTTPClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=jwks))
    ),
)
token: str = jwt.encode(
    {"iss": ISSUER, "sub": "user-1", "azp": "api", "exp": time.time() + 300},
    realm_key,
    algorithm="RS256",
    headers={"kid": "k1"},
)


async def main() -> None:
    claims = await verifier.verify(token, accepted_audiences=["api"])
    print(claims["sub"])  # user-1
    try:
        await verifier.verify("lixo", accepted_audiences=["api"])
    except OAuthTokenRejectedError as error:
        print(error.status_code, error.details["reason"])  # 401 malformed


asyncio.run(main())
```

- A lista de algoritmos é fechada (`("RS256",)` por padrão) e nunca é lida do
  token; `none` é recusado mesmo se você o listar.
- `aud`, `azp` e `client_id` são conferidos juntos: o Keycloak põe
  `"account"` em `aud` e o client em `azp`.
- Um `kid` desconhecido dispara no máximo uma busca do conjunto por
  `min_refresh_interval` (60 s), então tokens forjados não viram
  requisições ao IdP.

## Os erros

| Classe | Quando | HTTP |
| --- | --- | --- |
| `OAuthTokenRejectedError` | o token é inválido, venceu ou foi revogado | `401` |
| `OAuthTokenAudienceMismatchError` | o token é de outro aplicativo | `401` |
| `OAuthError` | o provedor recusou a troca do `code` ou o userinfo, ou respondeu sem token ou sem id | `502` |
| `OAuthProviderUnavailableError` | o IdP não respondeu; vale tentar de novo | `502` |
| `OAuthAudienceUnverifiableError` | falta configurar como conferir o token | `501` |

`OAuthProviderUnavailableError` é subclasse de `OAuthError`. Todos saem por
`make_error`, então uma camada web que registra as suas classes recebe as
dela (veja [Erros](errors.md)).

## Recapitulando

- `build_authorize_url` → `exchange_code` → `fetch_user`, com o `state`
  conferido por você.
- `verify_token_audience` antes de confiar num token que chegou pronto.
- `OIDCTokenVerifier` (extra `[oauth]`) confere o token do realm sem ir ao
  IdP.
