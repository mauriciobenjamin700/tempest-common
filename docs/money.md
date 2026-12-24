---
description: "Dinheiro sem float: ler e escrever valores em reais com Decimal exato, e taxa, divisão e rateio em centavos inteiros."
---

# Dinheiro

Dinheiro nunca passa por `float` aqui. `tempest_common.money` tem duas
metades: ler e escrever valores na notação brasileira com `Decimal` exato, e
calcular taxa e divisão de uma transação em **centavos inteiros**.

## Exemplo completo

```python
from decimal import Decimal

from tempest_common.money import (
    format_currency_br,
    format_percent_br,
    format_quantity_br,
    openpix_fee_cents,
    parse_currency_br,
    quantize_money,
    split_net,
)

amount: Decimal | None = parse_currency_br("R$ 2.930,00")
print(amount)  # 2930.00
assert amount is not None
print(format_currency_br(amount * Decimal("0.7")))  # R$ 2.051,00
print(format_currency_br(Decimal("-0.005")))  # -R$ 0,01
print(parse_currency_br("sem preço"))  # None
print(format_percent_br(Decimal("0.3")))  # 30,00%
print(format_quantity_br(Decimal("1250")))  # 1.250,00
print(quantize_money(Decimal("2.345")))  # 2.35

fee: int = openpix_fee_cents(10_000)
print(fee)  # 180
split = split_net(
    10_000,
    platform_bps=1_000,
    gateway_fee_cents=fee,
    residual_recipient="producer",
    shares_bps={"affiliate": 1_500},
)
print(dict(split.shares))  # {'affiliate': 1323, 'producer': 7497}
print(split.platform_cents + split.gateway_fee_cents + sum(split.shares.values()))  # 10000
```

## Ler um valor impresso

`parse_currency_br` aceita o que um documento imprime: com ou sem `R$`,
espaço, espaço não separável, e as duas convenções de separador. O **último**
separador decide qual é o decimal. `"2.930"` (um ponto e três dígitos) é
lido como dois mil novecentos e trinta.

Texto sem nenhum dígito devolve `None`, não zero: "o documento não imprimiu
preço" continua diferente de "o documento imprimiu R$ 0,00".

## Escrever um valor

`format_currency_br`, `format_percent_br` e `format_quantity_br` usam a
convenção brasileira (`.` nos milhares, `,` no decimal) **sem** `locale`, que
é global ao processo, depende do locale gerado no container e não é
thread-safe.

!!! tip "Arredondamento meio para cima"
    `quantize_money` usa `ROUND_HALF_UP`, não o arredondamento bancário que
    o `Decimal` faz por padrão. É o que a contabilidade brasileira e uma
    planilha feita à mão fazem, e é o que deixa um documento gerado bater
    centavo a centavo com o manual.

## Taxa e divisão em centavos

- `openpix_fee_cents(total)` aplica a tabela de taxas da OpenPix
  (`OPENPIX_FEE_TIERS`). Os valores são o contrato que um serviço negociou:
  passe o seu `OpenPixFeeTiers` em `tiers=` quando for outro.
- `split_net` tira a parte da plataforma (em basis points do **bruto**), a
  taxa do gateway e reparte o líquido entre os `shares_bps`. O
  `residual_recipient` fica com o resto, então o arredondamento de cada parte
  cai num recebedor conhecido e a soma sempre fecha o total.

### Rateio por peso

Um pagamento só que cobre três passagens precisa ser repartido entre elas, e
R$ 1,00 dividido por três não fecha. `allocate_cents` divide um total pelos
pesos sem sobrar nem faltar centavo:

```python
from tempest_common.money import allocate_cents

print(allocate_cents(100, [1, 1, 1]))  # [34, 33, 33]
print(allocate_cents(180, [5_000, 2_500, 0]))  # [120, 60, 0]
print(sum(allocate_cents(9_999, [3_350, 4_120, 2_530])))  # 9999
```

Cada item recebe a sua parte arredondada para baixo, e os centavos que sobram
vão para quem tem o maior resto; no empate, para o item que vem antes. O
resultado depende só da entrada, então o rateio refeito amanhã dá o mesmo
valor. Peso zero recebe zero. Total negativo, peso negativo ou nenhum peso
positivo levanta `ValueError`.

Um basis point é 0,01 %: `10_000` bp (`BASIS_POINTS_PER_UNIT`) é 100 %.

## Recapitulando

- `Decimal` para valores, centavos inteiros para taxa e divisão.
- `parse_currency_br` devolve `None` quando não há número.
- Só biblioteca padrão, nenhuma dependência.
