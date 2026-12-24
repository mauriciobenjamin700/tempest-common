---
description: "Webhooks: WebhookSignatureVerifier (HMAC) e RSAWebhookSignatureVerifier (RSA, extra [storage-encryption]) conferem a assinatura do corpo cru, sem framework."
---

# Webhooks

A rota que recebe um webhook é pública: qualquer um pode fazer um `POST`
nela. O que separa a entrega do provedor de uma forjada é a **assinatura do
corpo cru** que vem num header. São dois esquemas:

| Classe | Esquema | Quem usa |
| --- | --- | --- |
| `WebhookSignatureVerifier` | HMAC com segredo compartilhado | GitHub, Stripe |
| `RSAWebhookSignatureVerifier` | RSA `PKCS1v15` com a chave pública do provedor | OpenPix/Woovi |

As duas devolvem `bool` e não leem request nenhum: a sua camada web passa os
bytes do corpo e o valor do header.

## Instalação

O HMAC é só biblioteca padrão. O RSA usa o `cryptography`, do extra
`[storage-encryption]`:

```bash
uv add "tempest-common[storage-encryption]"
```

Sem o extra, `import tempest_common.security` funciona; `verify` do RSA
levanta `ImportError` citando o extra.

## HMAC

Os valores são os do exemplo que o GitHub publica na página "Validating
webhook deliveries":

```python
from tempest_common.security import WebhookSignatureVerifier

verifier: WebhookSignatureVerifier = WebhookSignatureVerifier(
    "It's a Secret to Everybody",
    header_name="X-Hub-Signature-256",
    prefix="sha256=",
)

body: bytes = b"Hello, World!"
header: str = "sha256=757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17"

print(verifier.verify(body, header))  # True
print(verifier.verify(b"Hello, World?", header))  # False
print(verifier.verify(body, "é"))  # False
```

- `header_name` não é lido aqui: é onde a sua camada web procura.
- `prefix` sai do valor antes da comparação, que é em tempo constante.
- Para o provedor que manda base64, `encoding="base64"`.
- `expected(body)` devolve a assinatura, para quem assina o próprio envio.

!!! warning "Passe os bytes que chegaram"
    Decodificar o JSON e serializar de novo muda espaço e ordem de chave, e
    a assinatura deixa de bater. Leia o corpo cru, confira, e só depois
    decodifique.

Segredo vazio é recusado na construção: um HMAC com chave vazia qualquer um
calcula.

```python
from tempest_common.security import WebhookSignatureVerifier

try:
    WebhookSignatureVerifier("")
except ValueError as error:
    print(error)  # webhook signing secret must not be empty
```

## Reenvio (replay)

A assinatura cobre só o corpo, então uma entrega capturada continua válida.
O provedor que assina o instante junto com o corpo resolve isso; a Stripe
assina `<timestamp>.<corpo>`:

```python
import time

from tempest_common.security import WebhookSignatureVerifier

verifier: WebhookSignatureVerifier = WebhookSignatureVerifier("whsec_exemplo")
body: bytes = b'{"type":"invoice.paid"}'
sent_at: int = int(time.time())
signature: str = verifier.expected(f"{sent_at}.".encode() + body)


def accepts(timestamp: int, body: bytes, signature: str) -> bool:
    signed: bytes = f"{timestamp}.".encode() + body
    return verifier.verify(signed, signature) and abs(time.time() - timestamp) <= 300


print(accepts(sent_at, body, signature))  # True
print(accepts(sent_at + 60, body, signature))  # False
```

Trocar o timestamp quebra a assinatura, e um timestamp velho é recusado pela
idade.

## RSA

O provedor assina com a chave privada dele e publica a pública. O exemplo
gera um par só para rodar sozinho:

```python
import base64

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from tempest_common.security import RSAWebhookSignatureVerifier

private: rsa.RSAPrivateKey = rsa.generate_private_key(public_exponent=65537, key_size=2048)
public_pem: bytes = private.public_key().public_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PublicFormat.SubjectPublicKeyInfo,
)
body: bytes = b'{"event":"OPENPIX:CHARGE_COMPLETED"}'
header: str = base64.b64encode(
    private.sign(body, padding.PKCS1v15(), hashes.SHA256())
).decode()

verifier: RSAWebhookSignatureVerifier = RSAWebhookSignatureVerifier(public_pem)
print(verifier.verify(body, header))  # True
print(verifier.verify(b"{}", header))  # False
print(verifier.verify(body, "isto não é base64"))  # False
```

`algorithm=` aceita `"sha256"` (padrão), `"sha384"` e `"sha512"`. Chave que
não é um PEM, ou que não é RSA, recusa toda entrega.

## No FastAPI

As classes de mesmo nome do `tempest-fastapi-sdk` acrescentam
`.dependency()`, que lê o corpo e o header do request e responde `401`.

## Recapitulando

- `WebhookSignatureVerifier` para HMAC, `RSAWebhookSignatureVerifier` para RSA.
- Sempre sobre os bytes crus, antes de decodificar.
- Replay se fecha com o timestamp **dentro** do que é assinado.
