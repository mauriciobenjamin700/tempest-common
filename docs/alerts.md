---
description: "Use para avisar alguém de uma falha crítica, uma vez por defeito; com deduplicação, teto por origem, canal de e-mail e canal próprio."
---

# Alertas

Uma falha crítica no log não acorda ninguém, e um e-mail por erro enche a caixa
no meio de um incidente. O `AlertNotifier` fica entre os dois: entrega **um
alerta por defeito por janela** e conta os que segurou.

Não precisa de extra.

## Exemplo completo

```python
import asyncio
from collections.abc import Sequence

from tempest_common.alerts import (
    AlertNotifier,
    AlertSchema,
    AlertSourceEnum,
    EmailAlertChannel,
)
from tempest_common.redaction import RedactionPolicy


class PrintMailer:
    """Troque pelo seu cliente de e-mail: só precisa deste método."""

    async def send(self, to: list[str], subject: str, body: str, /) -> None:
        """Mostra o que seria enviado."""
        print(to, subject)


async def oncall() -> Sequence[str]:
    """Diz quem recebe; é chamada uma vez por entrega."""
    return ["ops@example.com"]


def job_failed(name: str, error: Exception) -> AlertSchema:
    """Monta o alerta já sem segredo nem dado pessoal."""
    return AlertSchema(
        source=AlertSourceEnum.TASK_FAILURE,
        fingerprint=f"{name}:{type(error).__name__}",
        title=f"Job {name}: {type(error).__name__}",
        summary=RedactionPolicy().redact_text(str(error)),
        details={"job": name},
    )


async def main() -> None:
    notifier: AlertNotifier = AlertNotifier(
        EmailAlertChannel(PrintMailer()), oncall, environment="production"
    )
    alert: AlertSchema = job_failed("billing", TimeoutError("token=s3cr3t"))
    print(alert.summary)  # token=[REDACTED]
    print([await notifier.notify(alert) for _ in range(3)])


asyncio.run(main())
```

Sai um e-mail só, e a lista diz qual chamada entregou:

```text
token=[REDACTED]
['ops@example.com'] [ALERT] [production] Job billing: TimeoutError
[True, False, False]
```

O corpo é texto puro: título, resumo, origem, ambiente, data, cada item de
`details` e, se houver, o `traceback`. Assim uma mensagem de erro com HTML não
vira marcação na caixa do admin.

!!! warning "O `AlertSchema` não redige nada"
    Quem monta o alerta decide o que entra. Passe a mensagem por
    [`RedactionPolicy.redact_text`](redaction.md) antes, como no exemplo.

## O que é "o mesmo defeito"

É o `fingerprint`. Escolha partes que se repetem no mesmo defeito (nome do job e
tipo da exceção) e deixe de fora o que muda a cada vez (id, horário).

| Limite | Padrão | O que faz |
| --- | --- | --- |
| `window_seconds` | `900` | Depois de uma entrega, o mesmo `fingerprint` fica quieto por esse tempo. |
| `max_per_window` | `20` | Teto de entregas por janela, somando os `fingerprint` de **uma** origem. |

A próxima entrega do mesmo `fingerprint` informa em `suppressed` quantas foram
seguradas. O teto é por origem (`AlertSourceEnum`): uma enxurrada de relatos do
app não gasta a cota dos erros da API.

## Vários processos: conte no Redis

Por padrão cada processo conta sozinho, e dois workers entregam o mesmo defeito
duas vezes. Passe `backend=` com um `redis.asyncio.Redis` (ou outro
[`ThrottleBackend`](throttle.md)) para dividir a contagem. Se o backend falhar,
o notifier registra um `WARNING` e conta em memória: o alerta sai.

## Seu próprio canal

Use um canal próprio para push ou chat. É uma classe com um método `send`:

```python
import asyncio
from collections.abc import Sequence

from tempest_common.alerts import AlertNotifier, AlertSchema, AlertSourceEnum


class ChatChannel:
    """Entrega o alerta num chat; aqui, só guarda o texto."""

    def __init__(self) -> None:
        """Começa sem mensagem."""
        self.messages: list[str] = []

    async def send(self, alert: AlertSchema, recipients: Sequence[str], /) -> None:
        """Uma mensagem por destinatário."""
        self.messages += [f"{room}: {alert.title}" for room in recipients]


async def rooms() -> Sequence[str]:
    """As salas que recebem."""
    return ["#plantao"]


async def main() -> None:
    channel: ChatChannel = ChatChannel()
    notifier: AlertNotifier = AlertNotifier(channel, rooms)
    notifier.dispatch(
        AlertSchema(
            source=AlertSourceEnum.CONSUMER_FAILURE,
            fingerprint="orders",
            title="Consumer orders parou",
            summary="sem conexão",
        )
    )
    await notifier.drain()
    print(channel.messages)  # ['#plantao: Consumer orders parou']


asyncio.run(main())
```

`dispatch` agenda a entrega e volta na hora, para um caminho que precisa
responder antes do envio. `drain` espera os agendados: chame no encerramento.

## O alerta nunca vira um segundo erro

`notify` não levanta exceção. Canal que falha, lista de destinatários vazia ou
consulta que quebra viram um registro no logger `tempest_common.alerts`, e a
chamada devolve `False`.

!!! info "No `tempest-fastapi-sdk`"
    O SDK acrescenta quem monta o alerta (o `5xx` da API, o crash do app) e os
    destinatários lidos do `.env` ou da tabela de usuários.

## Recapitulando

- `AlertNotifier(canal, destinatários)` entrega um alerta por `fingerprint` por
  janela, com teto por origem, e nunca levanta exceção.
- `EmailAlertChannel` manda texto puro por qualquer objeto com
  `send(to, subject, body)`.
- `backend=` com Redis divide a contagem entre processos.
- Redija a mensagem antes de montar o `AlertSchema`.
