---
description: "configure_logging, configure_root_once, JSONFormatter e LogUtils: log JSON com request id, um arquivo por nível com rotação e redação opcional."
---

# Logging

`tempest_common.logging` escreve log estruturado: uma linha JSON por
registro, com o [request id](context.md) da requisição em andamento e os
campos de `extra` no topo do objeto.

## Configurar um logger

`configure_logging` instala um handler JSON no stdout e, com `log_dir`, um
arquivo por nível (`debug.log` ... `critical.log`) mais o `500.log`, todos
com rotação por tamanho (10 MB, 5 cópias).

```python
import json
import tempfile
from pathlib import Path

from tempest_common.context import clear_request_id, set_request_id
from tempest_common.logging import configure_logging

with tempfile.TemporaryDirectory() as tmp:
    logger = configure_logging(
        "INFO",
        logger_name="billing",
        log_dir=tmp,
        stdout=False,
        redact=True,
    )
    token = set_request_id("req-42")
    try:
        logger.info("cobrança para ana@example.com", extra={"amount": 100})
    finally:
        clear_request_id(token)

    print(sorted(path.name for path in Path(tmp).iterdir()))  # ['500.log', 'critical.log', 'debug.log', 'error.log', 'info.log', 'warning.log']
    line = json.loads((Path(tmp) / "info.log").read_text().splitlines()[0])
    print(line["message"], line["request_id"], line["amount"])  # cobrança para [REDACTED] req-42 100

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
```

Cada arquivo recebe **só** o seu nível: um `ERROR` não aparece em
`warning.log`. `redact=True` pendura um
[`RedactionFilter`](redaction.md) em cada handler; passe uma
`RedactionPolicy` para somar chaves do seu domínio.

!!! tip "Rotação por tempo"
    `rotate_when="midnight"` (ou `"H"`, `"D"`, `"W0"`...) troca a rotação por
    tamanho pela de tempo; `max_bytes=0` desliga a rotação para quando o
    `logrotate` do host já cuida disso.

## O logger raiz, uma vez só

Chamar `configure_logging` em cada módulo dá a cada um o próprio conjunto
de handlers, todos abrindo os **mesmos** seis arquivos. `configure_root_once`
configura o logger raiz na primeira chamada e ignora as seguintes; os
loggers dos módulos só propagam para ele.

```python
import logging

from tempest_common.logging import configure_root_once

root = configure_root_once(level="INFO", file_output=False)
again = configure_root_once(level="DEBUG")

print(root is again, logging.getLevelName(root.level))  # True INFO
```

Num projeto Django, chame no `AppConfig.ready()` do seu app.
`reinitialize_logging()` religa os loggers que o `logging.config.fileConfig`
(o do `env.py` do Alembic, por exemplo) desliga e zera a trava, para a
próxima `configure_root_once` instalar os handlers de novo.

## `LogUtils`

`LogUtils` configura e guarda um logger, e recebe os campos como keyword:

```python
import json
import tempfile
from pathlib import Path

from tempest_common.logging import LogUtils

with tempfile.TemporaryDirectory() as tmp:
    log = LogUtils("orders", log_dir=tmp, stdout=False, scope="logger")
    log.info("pedido criado", order_id=7)

    line = json.loads((Path(tmp) / "info.log").read_text().splitlines()[0])
    print(line["logger"], line["message"], line["order_id"])  # orders pedido criado 7

    for handler in list(log.logger.handlers):
        log.logger.removeHandler(handler)
        handler.close()
```

`log.error_500(...)` grava um `ERROR` que também vai para o `500.log`, o
arquivo das falhas graves.

Todo método de nível aceita `exc_info`: `True`, `"auto"` (só quando há exceção
em andamento) ou **a exceção**. Com ela dá para gravar o traceback sem o dado
que a causou: veja
[Exceção sem o valor recusado](redaction.md#excecao-sem-o-valor-recusado).

## Estado compartilhado

A trava de `configure_root_once` é a global `_root_configured` do módulo
`tempest_common.logging.config`. É estado do processo: o
`tempest-fastapi-sdk` reexporta estas funções (`tempest_fastapi_sdk.core`,
`tempest_fastapi_sdk.utils.LogUtils`) e não tem trava própria.

## Recapitulando

- `configure_logging`: JSON no stdout, um arquivo por nível com rotação,
  `redact=` opcional.
- `configure_root_once`: o logger raiz, uma vez por processo.
- `LogUtils`: campos como keyword, `error_500` para o `500.log`.
