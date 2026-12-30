---
description: "Use para contar acessos por dia, visitantes únicos e conversão de funil no Redis, com retenção; cobre ProductMetrics, DailySeries e FunnelStep."
---

# Métricas de produto

Quantos pedidos por dia? Quantas pessoas diferentes visitaram no mês? Quantas
que começaram o cadastro terminaram? O `ProductMetrics` guarda essas respostas
no Redis que você já usa, um dia por chave, e apaga cada dia quando a retenção
acaba.

!!! info "Instalação"
    O store recebe um cliente pronto (`redis.asyncio.Redis`) e só chama `eval`.
    Este pacote não importa `redis`: instale o cliente que o seu projeto usa. Em
    teste, `uv add --dev "fakeredis[lua]"` roda os scripts.

## Exemplo completo

```python
import asyncio
from datetime import date, timedelta

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import DailySeries, ProductMetrics

ANA: str = "8c1f0e6b"
BIA: str = "d42a97c3"


async def main() -> None:
    metrics: ProductMetrics = ProductMetrics(FakeAsyncRedis(), retention_days=90)
    today: date = metrics.today()
    yesterday: date = today - timedelta(days=1)

    await metrics.count("order.paid")
    await metrics.count("order.paid")
    orders: DailySeries = await metrics.counts("order.paid", yesterday, today)
    print([item.value for item in orders.days], orders.total)  # [0, 2] 2

    await metrics.unique("visit", ANA, yesterday)
    await metrics.unique("visit", ANA)
    await metrics.unique("visit", BIA)
    visits: DailySeries = await metrics.uniques("visit", yesterday, today)
    print([item.value for item in visits.days], visits.total)  # [1, 2] 2

    await metrics.journey("signup.started", ANA)
    await metrics.journey("signup.started", BIA)
    await metrics.journey("signup.finished", ANA)
    steps: list[str] = ["signup.started", "signup.finished"]
    for step in await metrics.funnel(steps, today, today):
        print(step.step, step.sessions, step.conversion)


asyncio.run(main())
```

O funil imprime:

```text
signup.started 2 1.0
signup.finished 1 0.5
```

* `counts`, `uniques` e `funnel` incluem o primeiro e o último dia. Dia sem dado
  vem como `0`.
* O `total` de `uniques` são pessoas **diferentes** no intervalo. Ana veio nos
  dois dias e conta uma vez: dá 2, não 3.
* `conversion` é a parte da primeira etapa. Cada etapa conta sozinha: quem pulou
  uma etapa ainda aparece na seguinte.

!!! danger "Mande o identificador já anonimizado"
    `member` e `session` vão para o Redis como você passou, e um Redis com
    `appendonly` grava os dois em disco. Passe um hash com chave secreta, nunca o
    IP, o e-mail ou o id do usuário.

## Visitantes por IP

Use [`hash_client_ip`](client-ip.md) para transformar o IP num membro. Um valor
que não é IP devolve `None`, e aí não há o que contar:

```python
import asyncio
from datetime import date, timedelta

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import ProductMetrics
from tempest_common.redaction import hash_client_ip

SECRET: str = "um-segredo-do-servico"


async def visit(metrics: ProductMetrics, ip: str, day: date) -> None:
    """Conta o visitante sem guardar o IP."""
    member: str | None = hash_client_ip(ip, SECRET, "visits")
    if member is not None:
        await metrics.unique("visit", member, day)


async def main() -> None:
    metrics: ProductMetrics = ProductMetrics(FakeAsyncRedis())
    today: date = metrics.today()
    yesterday: date = today - timedelta(days=1)
    for day in (yesterday, today):
        await visit(metrics, "203.0.113.45", day)
    await visit(metrics, "unknown", today)
    print((await metrics.uniques("visit", yesterday, today)).total)  # 1


asyncio.run(main())
```

!!! warning "Data na finalidade muda o `total`"
    Com a data dentro da finalidade (`"visits:2026-12-24"`), a mesma pessoa tem
    um hash por dia. A contagem de cada dia continua certa, mas o `total` do
    intervalo vira a soma dos dias. Deixe a finalidade fixa, ou com o mês
    (`"visits:2026-12"`), quando precisar de visitantes únicos no período.

## O número de únicos é uma estimativa

Os únicos usam o HyperLogLog do Redis: ele não guarda quem veio, só uma
estimativa de quantos. Por isso a chave fica pequena e dias diferentes podem ser
somados sem repetir ninguém.

Num Redis 7.4, com 100.000 membros e 30 repetições, o erro médio (RMS) foi de
0,64% e o maior, de 1,57%. Uma chave ocupou 440 bytes com 100 membros e cerca de
14 KB com 10.000 ou mais. As contagens de `count` são exatas.

## Retenção

Use `retention_days` para dizer por quantos dias um dia encerrado continua
legível (90 por padrão, até 3650).

* O prazo é fixo: fim do dia, em UTC, mais a retenção. Escrever de novo não o
  estende.
* Um intervalo maior que a retenção levanta `ValueError`, porque os dias
  apagados apareceriam como zero.
* Escrever num dia que já passou da retenção não deixa chave.

## Que dia é hoje

Sem `day`, a escrita vai para o dia atual em UTC. No Brasil o dia UTC vira às
21h, então passe o fuso do seu relatório:

```python
from datetime import date
from zoneinfo import ZoneInfo

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import ProductMetrics

metrics: ProductMetrics = ProductMetrics(
    FakeAsyncRedis(), tz=ZoneInfo("America/Sao_Paulo")
)
today: date = metrics.today()
```

## Quando o Redis falha

* **Escrita** que falha é registrada em `tempest.metrics` e descartada: a métrica
  não derruba a requisição. O log leva o nome da chave, sem o membro.
* **Leitura** que falha levanta a exceção: um painel não deve mostrar zero quando
  o Redis está fora.

Quando o chamador precisa saber se a gravação foi aceita — por exemplo, num
backfill que apaga a chave legada depois de copiar — passe `strict=True` no
construtor ou na chamada. Para enviar várias escritas num único round trip
atômico, use `async with metrics.batch()`:

```python
import asyncio
from datetime import date

from fakeredis import FakeAsyncRedis

from tempest_common.metrics import ProductMetrics


async def main() -> None:
    metrics: ProductMetrics = ProductMetrics(FakeAsyncRedis(), strict=True)
    today: date = metrics.today()

    async with metrics.batch() as batch:
        batch.count("visits", today, amount=10)
        batch.unique("visit", "8c1f0e6b", today)

    print((await metrics.counts("visits", today, today)).total)  # 10


asyncio.run(main())
```

A leitura toca uma chave por dia num script só, então o alvo é um Redis avulso
(ou um slot de cluster, com `{hash tag}` no `prefix`).

!!! info "No `tempest-fastapi-sdk`"
    `MetricSeries(series.points)` desenha a série no admin, e
    `MetricTrend(value=atual.total, previous=anterior.total)` compara dois
    períodos.

## Recapitulando

- `count` soma, `unique` conta pessoas diferentes, `journey` marca a etapa de um
  funil.
- `count(nome, amount=7)` soma 7 numa chamada só. Serve para média: quando a
  sessão compra, some quantas buscas ela fez, conte a compra em outro nome e
  divida os dois totais do dia. `amount` abaixo de 1 levanta `ValueError`.
- `counts` e `uniques` devolvem uma `DailySeries`, com `days`, `total` e `points`;
  `funnel` devolve um `FunnelStep` por etapa.
- Cada dia expira sozinho no fim da retenção.
- Anonimize o membro e a sessão antes de chamar.
