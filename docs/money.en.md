---
description: "Money without float: reading and writing Brazilian real amounts as exact Decimal, and fees, splits and allocation in integer cents."
---

# Money

Money never goes through `float` here. `tempest_common.money` has two
halves: reading and writing amounts in Brazilian notation as exact
`Decimal`, and computing a transaction's fee and split in **integer cents**.

## Complete example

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
print(parse_currency_br("no price"))  # None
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

## Reading a printed amount

`parse_currency_br` takes what a document prints: with or without `R$`,
spaces, non-breaking spaces, and both separator conventions. The **last**
separator decides which one is decimal. `"2.930"` (one dot and three
digits) reads as two thousand nine hundred and thirty.

Text without any digit returns `None`, not zero: "the document printed no
price" stays different from "the document printed R$ 0,00".

## Writing an amount

`format_currency_br`, `format_percent_br` and `format_quantity_br` use the
Brazilian convention (`.` for thousands, `,` for decimals) **without**
`locale`, which is process-global, depends on the locale being generated in
the container, and is not thread-safe.

!!! tip "Round half up"
    `quantize_money` uses `ROUND_HALF_UP`, not the banker's rounding
    `Decimal` does by default. It is what Brazilian accounting and a
    hand-built spreadsheet do, and it is what lets a generated document match
    the manual one cent for cent.

## Fees and splits in cents

- `openpix_fee_cents(total)` applies the OpenPix fee schedule
  (`OPENPIX_FEE_TIERS`). The values are the contract a service negotiated:
  pass your own `OpenPixFeeTiers` in `tiers=` when yours differ.
- `split_net` takes the platform's cut (basis points of the **gross**), the
  gateway fee, and divides the net among `shares_bps`. The
  `residual_recipient` takes the rest, so every share's rounding lands on one
  known payee and the parts always add up to the total.

### Allocation by weight

One payment that covers three tickets has to be divided among them, and
R$ 1.00 over three does not come out even. `allocate_cents` divides a total by
weight with no cent left over or missing:

```python
from tempest_common.money import allocate_cents

print(allocate_cents(100, [1, 1, 1]))  # [34, 33, 33]
print(allocate_cents(180, [5_000, 2_500, 0]))  # [120, 60, 0]
print(sum(allocate_cents(9_999, [3_350, 4_120, 2_530])))  # 9999
```

Each item takes its part rounded down, and the cents left over go to the
largest remainder; on a tie, to the item that comes first. The result depends
only on the input, so the same allocation redone tomorrow gives the same
values. A weight of zero gets zero. A negative total, a negative weight or no
positive weight raises `ValueError`.

A basis point is 0.01 %: `10_000` bp (`BASIS_POINTS_PER_UNIT`) is 100 %.

## Recap

- `Decimal` for amounts, integer cents for fees and splits.
- `parse_currency_br` returns `None` when there is no number.
- Standard library only, no dependency.
