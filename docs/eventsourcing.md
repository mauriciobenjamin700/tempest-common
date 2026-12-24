---
description: "Event sourcing sem framework: DomainEvent, EventRegistry, o protocolo EventStore, Aggregate, o WrongExpectedVersionError (409) e o KurrentDBEventStore (extra [kurrentdb])."
---

# Event sourcing

Em event sourcing o estado de um agregado não fica numa linha que se
atualiza: ele é a soma dos eventos que aconteceram com ele. Salvar é
acrescentar eventos a um *stream*; carregar é reaplicar esses eventos.

`tempest_common.eventsourcing` traz a parte que não depende de banco:

- `DomainEvent`: o payload tipado (Pydantic) de cada evento, imutável;
- `EventRegistry`: guarda cada classe pelo nome de tipo, para codificar e
  decodificar;
- `EventStore`: o protocolo que todo backend cumpre (append com concorrência
  otimista, leitura de stream, log global `$all`, snapshots);
- `Aggregate` + `AggregateRepository`: carrega reaplicando o stream e salva
  com um único append;
- `WrongExpectedVersionError` (`409`) e `wrong_expected_version_error`, o
  conflito de concorrência;
- `KurrentDBEventStore`: o protocolo sobre o KurrentDB (extra
  `[kurrentdb]`).

O `SqlEventStore` sobre SQLAlchemy, as tabelas dele e o `ProjectionRunner`
ficam no `tempest-fastapi-sdk`, que implementa este protocolo e reexporta os
mesmos objetos daqui.

## Exemplo completo: evento, agregado e registro

```python
from typing import ClassVar

from tempest_common.eventsourcing import Aggregate, DomainEvent, EventRegistry


class OrderPlaced(DomainEvent):
    event_type: ClassVar[str] = "order.placed"

    order_id: str
    total_cents: int


class Order(Aggregate):
    def __init__(self, aggregate_id: str) -> None:
        super().__init__(aggregate_id)
        self.total_cents: int = 0

    def place(self, total_cents: int) -> None:
        self.record(OrderPlaced(order_id=self.aggregate_id, total_cents=total_cents))

    def apply(self, event: DomainEvent) -> None:
        if isinstance(event, OrderPlaced):
            self.total_cents += event.total_cents


registry = EventRegistry(OrderPlaced)
order = Order("42")
order.place(990)
print(order.total_cents)  # 990
print(len(order.pending_events))  # 1

name, data = registry.encode(order.pending_events[0])
print(name, data)  # order.placed {'order_id': '42', 'total_cents': 990}
print(registry.decode(name, data) == order.pending_events[0])  # True
```

O que aconteceu:

1. `OrderPlaced` declara `event_type`: é o nome gravado. Declare-o antes de
   gravar o primeiro evento, para renomear a classe sem órfãos no banco.
2. `place` é um comando: decide o evento e chama `record`, que aplica
   (`apply`) e enfileira em `pending_events`.
3. O registro codifica o evento em `(nome, objeto JSON)` e decodifica de
   volta na mesma classe. Tipo não registrado levanta
   `UnknownEventTypeError` (um `LookupError`) nos dois sentidos.

Com um `EventStore`, `AggregateRepository(store, Order,
stream_prefix="order-")` faz `load("42")` (reaplica o stream `order-42`,
depois do último snapshot se `snapshot_every` estiver ligado) e
`save(order)` (um append com a versão carregada como `expected_version`).

## Exemplo completo: o conflito de concorrência

Dois processos carregaram o agregado na versão `3`; o primeiro salvou. O
append do segundo espera `3` e acha `4`. O backend levanta o que
`wrong_expected_version_error` devolve:

```python
from tempest_common.eventsourcing import (
    WrongExpectedVersionError,
    wrong_expected_version_error,
)

try:
    raise wrong_expected_version_error(
        "order-42", expected_version=3, actual_version=4
    )
except WrongExpectedVersionError as exc:
    print(exc.status_code, exc.code)  # 409 EVENTSOURCING_WRONG_EXPECTED_VERSION
    print(exc.message)  # Stream 'order-42' expected version 3, actual 4
    print(exc.actual_version)  # 4
```

A reação certa é recarregar o agregado e decidir de novo. Repetir o mesmo
append às cegas descarta a decisão do outro processo.

!!! tip "Por que um builder, e não `raise WrongExpectedVersionError(...)`"
    `wrong_expected_version_error` passa por
    [`make_error`](errors.md). Uma camada web que registrou a subclasse dela
    (`register_error_class(WrongExpectedVersionError, ...)`) recebe essa
    subclasse, com o mesmo `code`, `message` e `details`, e o
    `except WrongExpectedVersionError` continua pegando.

## KurrentDB: `KurrentDBEventStore`

O protocolo sobre o KurrentDB (antigo EventStoreDB) vem no extra
`[kurrentdb]`:

```bash
uv add "tempest-common[kurrentdb]"
docker run -d --name kurrentdb -p 127.0.0.1:2113:2113 \
  -e KURRENTDB_INSECURE=true kurrentplatform/kurrentdb:26.2.3
```

```py
import asyncio
from typing import ClassVar

from tempest_common.eventsourcing import (
    DomainEvent,
    EventRegistry,
    KurrentDBEventStore,
    StreamStateEnum,
    WrongExpectedVersionError,
)


class OrderPlaced(DomainEvent):
    event_type: ClassVar[str] = "order.placed"

    order_id: str
    total_cents: int


async def main() -> None:
    store = KurrentDBEventStore.from_uri(
        "kurrentdb://127.0.0.1:2113?Tls=false",
        registry=EventRegistry(OrderPlaced),
    )
    placed = OrderPlaced(order_id="42", total_cents=990)
    try:
        first = await store.append(
            "order-42", [placed], expected_version=StreamStateEnum.NO_STREAM
        )
        print(first.version)  # 0
        try:
            await store.append(
                "order-42", [placed], expected_version=StreamStateEnum.NO_STREAM
            )
        except WrongExpectedVersionError as error:
            print(error.expected_version, error.actual_version)  # no_stream 0
    finally:
        await store.close()


asyncio.run(main())
```

O que muda por baixo do protocolo:

- `read_all` e `subscribe_all` só trazem tipos registrados, e
  `after_position` é exclusivo nos dois. No cliente oficial, um inclui a
  posição e o outro não.
- O metadata usa as chaves `$correlationId` e `$causationId` do KurrentDB.
- O snapshot mora no stream `snapshot-<stream>`, com `$maxCount: 1`.
- O cliente é importado no primeiro uso: `import tempest_common.eventsourcing`
  funciona sem o extra, e `from_uri` levanta `ImportError` citando
  `tempest-common[kurrentdb]`.

!!! info "Medido em"
    KurrentDB 26.2.3 com `kurrentdbclient` 1.3.0 (o piso do extra) e 1.3.6,
    por `make test-docker`. Outra versão do servidor não foi exercitada.

## Recapitulando

- Evento é fato imutável; o estado é a soma dos eventos.
- `EventRegistry` liga o nome gravado à classe.
- `Aggregate.record` aplica e enfileira; `AggregateRepository` carrega e
  salva sobre qualquer `EventStore`.
- Conflito é `WrongExpectedVersionError` (`409`), construído por
  `wrong_expected_version_error`.
- `KurrentDBEventStore.from_uri(...)` é o backend que vem aqui, no extra
  `[kurrentdb]`.
