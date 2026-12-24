---
description: "IdTokenSigner: token compacto, determinístico e sem estado sobre um UUID, para QR code de check-in e link de confirmação. HMAC-SHA256, só biblioteca padrão."
---

# Ids assinados

O QR code de um check-in carrega o id da inscrição. Se for só o id, quem
adivinhar outro entra no lugar de outra pessoa. `IdTokenSigner` põe junto a
prova de que foi o seu serviço que escreveu aquele id, sem tabela e sem
validade.

## Instalação

Só biblioteca padrão; nenhum extra.

## Exemplo completo

```python
from uuid import UUID

from tempest_common.security import IdTokenSigner

signer: IdTokenSigner = IdTokenSigner("segredo-da-aplicacao", "check-in")
registration: UUID = UUID("6f1c2d3e-4b5a-6978-8796-a5b4c3d2e1f0")

token: str = signer.sign(registration)
print(token)  # v1.6f1c2d3e4b5a69788796a5b4c3d2e1f0.2NURxkn5UUuRjmklGi5v69ZOxzhI2WP6tr37ck4F1Rw
print(signer.verify(token) == registration)  # True

other: str = token.replace("6f1c", "0000")
print(signer.verify(other))  # None
print(signer.verify("lixo"))  # None

download: IdTokenSigner = IdTokenSigner("segredo-da-aplicacao", "download")
print(download.verify(token))  # None
```

- O formato é `v<versão>.<id em hexadecimal>.<assinatura>`: 79 caracteres
  que não precisam de escape em URL.
- O mesmo id dá sempre o mesmo token: dá para redesenhar o QR code em vez de
  guardar a imagem.
- `verify` devolve `None` para tudo o que não foi o próprio signer que
  escreveu, sem exceção: assinatura alterada ou truncada, outro contexto,
  outra versão, id em maiúscula ou com hífen.

## Um contexto por uso

O segundo argumento separa os usos: o token de `"check-in"` não vale em
`"download"`. A chave é derivada do segredo com o contexto, então reusar o
`JWT_SECRET` é seguro.

## Trocar o segredo

Assine com uma `version` nova e continue lendo a antiga enquanto houver
token dela em circulação:

```python
from uuid import UUID, uuid4

from tempest_common.security import IdTokenSigner

previous: IdTokenSigner = IdTokenSigner("segredo-antigo", "check-in")
current: IdTokenSigner = IdTokenSigner("segredo-novo", "check-in", version=2)


def read(token: str) -> UUID | None:
    return current.verify(token) or previous.verify(token)


record: UUID = uuid4()
print(read(previous.sign(record)) == record)  # True
print(read(current.sign(record)) == record)  # True
```

!!! warning "O que ele não faz"
    O id fica legível para quem tem o token: é assinatura, não cifra. O token
    não vence e não é revogado sozinho. Depois do `verify`, busque o registro
    e confira o estado dele (inscrição cancelada, check-in já feito). Para
    link com validade, use [URLs assinadas](signed-urls.md); para uso único,
    um [token opaco](security.md#tokens-opacos).

## Recapitulando

- `IdTokenSigner(segredo, contexto)` com `sign(id)` e `verify(token)`.
- Sem estado e determinístico: serve para papel impresso.
- `version` troca o segredo sem invalidar tudo de uma vez.
