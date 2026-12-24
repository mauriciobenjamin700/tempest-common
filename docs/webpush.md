---
description: "Notificação Web Push assinada com VAPID sem framework web: WebPushDispatcher envia para um navegador ou para muitos, separa a inscrição morta da falha passageira e recusa endpoint da rede interna."
---

# Web Push

O navegador que aceita notificações entrega uma **inscrição**: um endereço no
serviço de push dele (Google, Mozilla, Apple, Microsoft) e duas chaves. Para
notificar, o servidor cifra a mensagem com essas chaves, assina o pedido com
a chave VAPID e faz um `POST` no endereço. `WebPushDispatcher` faz isso e diz
quais inscrições apagar.

## Instalação

```bash
uv add "tempest-common[webpush]"  # pywebpush + cryptography
```

Os schemas não precisam do extra; ele é importado no primeiro envio.

## As chaves VAPID

Gere o par uma vez e use o mesmo em todo deploy. O extra já traz o comando:

```bash
vapid --gen                    # private_key.pem e public_key.pem
vapid --applicationServerKey   # a chave pública que o navegador recebe
```

`vapid_private_key` aceita o **caminho** do `private_key.pem`, ou a chave em
base64url. O texto do PEM não é aceito.

## Exemplo completo

```python
import json

from tempest_common.webpush import (
    WebPushDispatcher,
    WebPushError,
    WebPushGoneError,
    WebPushPayloadSchema,
    WebPushSubscriptionSchema,
)

dispatcher: WebPushDispatcher = WebPushDispatcher(
    "private_key.pem",
    vapid_subject="mailto:ops@example.com",
)


async def notify(subscription: WebPushSubscriptionSchema) -> str:
    payload = WebPushPayloadSchema(title="Pedido enviado", url="/pedidos/42")
    try:
        await dispatcher.send(subscription, payload)
    except WebPushGoneError:
        return "apague a inscrição"
    except WebPushError:
        return "falhou agora; tente depois"
    return "entregue ao serviço de push"


from_the_browser: str = json.dumps(
    {
        "endpoint": "https://fcm.googleapis.com/fcm/send/abc",
        "expirationTime": None,
        "keys": {"p256dh": "BNc8...", "auth": "kQ9p..."},
    }
)
subscription: WebPushSubscriptionSchema = (
    WebPushSubscriptionSchema.model_validate_json(from_the_browser)
)
print(subscription.keys.auth)  # kQ9p...
print(WebPushPayloadSchema(title="Oi", url="/").to_json())  # {"title":"Oi","url":"/"}
```

`WebPushSubscriptionSchema` lê o JSON de `PushSubscription.toJSON()` como o
navegador manda. `WebPushPayloadSchema` tem os campos que o service worker do
`tempest-react-sdk` lê; o destino do clique é o `url` de fora, não o de
dentro de `data`. Um `dict`, `str` ou `bytes` também serve de payload.

!!! warning "O `sub` é conferido na construção"
    `vapid_subject` precisa ser `mailto:<e-mail>` ou `https://<host>`; outra
    coisa é `ValueError` já aqui (veja
    [Sujeito VAPID](security.md#sujeito-vapid)).

## Enviar para muitos

`send_many` envia em paralelo e devolve os endereços que nunca mais vão
funcionar, para você apagar. A falha de um não interrompe os outros:

```python
import asyncio

from tempest_common.webpush import (
    WebPushDispatcher,
    WebPushKeysSchema,
    WebPushSubscriptionSchema,
)

dispatcher: WebPushDispatcher = WebPushDispatcher(
    "private_key.pem", vapid_subject="mailto:ops@example.com"
)
keys: WebPushKeysSchema = WebPushKeysSchema(p256dh="BNc8...", auth="kQ9p...")
internal: WebPushSubscriptionSchema = WebPushSubscriptionSchema(
    endpoint="https://127.0.0.1/push", keys=keys
)

dead: list[str] = asyncio.run(
    dispatcher.send_many([internal], {"title": "Oi"}, max_concurrency=50)
)
print(dead)  # ['https://127.0.0.1/push']
```

Volta na lista:

- a inscrição que o serviço de push declara morta: `404` ou `410`, e o `400`
  do serviço da Microsoft, que é como ele diz isso;
- a que tem chaves com que não dá para cifrar;
- a que aponta para um endereço proibido, como a do exemplo.

Falha passageira (tempo esgotado, `5xx`, erro de DNS) vai para o log e fica
fora da lista. Passe `max_concurrency` num envio para muita gente; sem ele,
todos os pedidos saem de uma vez.

## O endereço vem do cliente

Quem se inscreve escolhe a URL que o seu servidor vai chamar. O dispatcher só
aceita `https` para host público, conecta no mesmo IP que conferiu, não segue
redirect e tem tempo limite (`timeout`, 10 s). Rode a mesma conferência ao
receber a inscrição:

```python
import asyncio

from tempest_common.webpush import WebPushDispatcher, WebPushEndpointRefusedError

dispatcher: WebPushDispatcher = WebPushDispatcher(
    "private_key.pem", vapid_subject="mailto:ops@example.com"
)


async def main() -> None:
    try:
        await dispatcher.check_endpoint("https://10.0.0.8/admin")
    except WebPushEndpointRefusedError as error:
        print(error.permanent)  # True


asyncio.run(main())
```

Com um serviço de push próprio na rede interna, passe
`allow_private_networks=True`.

## Os erros

| Classe | Quando | O que fazer |
| --- | --- | --- |
| `WebPushGoneError` | a inscrição não volta | apagar |
| `WebPushEndpointRefusedError` | endereço recusado antes do envio | apagar se `permanent` |
| `WebPushConfigurationError` | os claims VAPID não podem ser assinados | corrigir a configuração |
| `WebPushError` | qualquer outra falha; base das três | tentar depois |

São `RuntimeError`, não erros HTTP: o envio quase sempre roda fora de uma
requisição.

## Recapitulando

- `WebPushDispatcher(chave, vapid_subject=...)` no extra `[webpush]`.
- `send` para um, `send_many` para muitos; apague o que ele devolver.
- `check_endpoint` antes de gravar a inscrição.
