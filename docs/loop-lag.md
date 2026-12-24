---
description: "Use para achar o que trava o event loop; contém LoopLagMonitor, a captura do stack por uma thread watchdog e o envio do atraso a um MetricSink."
---

# Atraso do event loop

Uma chamada síncrona dentro de código `async` (um parse pesado, um `bcrypt`
sem `to_thread`) trava todas as corrotinas do processo ao mesmo tempo. A
latência por operação não aponta o culpado, porque tudo atrasa junto.

O `LoopLagMonitor` mede o atraso do event loop e, quando um bloqueio passa do
limite, loga o stack da thread do loop capturado **enquanto** ela ainda está
bloqueada. Faz parte da base, sem extra.

## Exemplo completo

```python
import asyncio
import logging
import time

from tempest_common.metrics import LoopLagMonitor, RecordingSink


class Capture(logging.Handler):
    """Guarda os avisos do monitor."""

    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Guarda a mensagem formatada."""
        self.messages.append(record.getMessage())


capture: Capture = Capture()
logger: logging.Logger = logging.getLogger("app.loop_lag")
logger.addHandler(capture)
logger.propagate = False


def parse_heavy_payload() -> None:
    """Bloqueia a thread do loop: o defeito que queremos achar."""
    time.sleep(0.4)


async def main() -> None:
    sink: RecordingSink = RecordingSink()
    async with LoopLagMonitor(
        interval_s=0.05,
        sink=sink,
        block_threshold_ms=100,
        labels={"component": "worker"},
        logger=logger,
    ):
        await asyncio.sleep(0.12)
        parse_heavy_payload()
        await asyncio.sleep(0.12)
    print(sink.records[0].key)  # loop.lag
    print(max(record.duration_ms for record in sink.records) > 200)  # True
    print("parse_heavy_payload" in capture.messages[0])  # True


asyncio.run(main())
```

## Como funciona

* Uma task faz `await asyncio.sleep(interval_s)` em loop e envia
  `max(0.0, loop.time() - esperado) * 1000` para `sink.record(key, ...)`.
* Uma thread daemon (só quando `block_threshold_ms` não é `None`) dorme até o
  prazo da sonda mais o limite. Se a sonda não avançou, ela captura
  `sys._current_frames()` da thread do loop e emite **um** `WARNING` por ciclo
  bloqueado. O topo do stack vai como `exemplar={"frame": ...}` na medição
  seguinte.

Isso evita `loop.set_debug(True)` e `slow_callback_duration`, que instrumentam
todo callback mesmo com o loop saudável.

## Parâmetros

| Parâmetro | Padrão | O que faz |
| --- | --- | --- |
| `interval_s` | `0.5` | Intervalo entre medições, em segundos (`> 0`). |
| `sink` | `None` | [`MetricSink`](metrics.md) que recebe o atraso em milissegundos. |
| `block_threshold_ms` | `100` | Atraso que dispara a captura do stack. `None` desliga a thread. |
| `key` | `"loop.lag"` | Chave enviada ao sink. |
| `labels` | `None` | Rótulos de baixa cardinalidade (`component`, `pid`). |
| `logger` | `tempest.loop_lag` | Logger que recebe o aviso. |

Fora de um `async with`, use `start()` e `await stop()`. Os dois podem ser
chamados mais de uma vez. Um sink que levanta é logado em `tempest.metrics`, e
o monitor segue medindo.

## Recapitulando

- `LoopLagMonitor` mede o atraso com uma task e envia a um `MetricSink`.
- Com `block_threshold_ms`, uma thread captura o stack de quem bloqueou, uma
  vez por ciclo.
- Ligue um por processo: cada worker tem o próprio event loop.
