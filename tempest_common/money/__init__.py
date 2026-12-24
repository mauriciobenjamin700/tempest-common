"""Money without ``float``: Brazilian notation and fee/split arithmetic.

* :func:`parse_currency_br` / :func:`format_currency_br` /
  :func:`format_percent_br` / :func:`format_quantity_br` /
  :func:`quantize_money` — read a printed ``"R$ 2.930,00"`` into an exact
  :class:`~decimal.Decimal` and render one back, rounding half away from
  zero, without ``locale``.
* :func:`openpix_fee_cents` / :func:`split_net` — fees and splits in
  integer cents, percentages in basis points, every split adding back up to
  the total.
* :func:`allocate_cents` — one amount divided by weight, to the last cent.

No dependency beyond the standard library.
"""

from tempest_common.money.allocation import allocate_cents as allocate_cents
from tempest_common.money.currency import CENT as CENT
from tempest_common.money.currency import HUNDRED as HUNDRED
from tempest_common.money.currency import format_currency_br as format_currency_br
from tempest_common.money.currency import format_percent_br as format_percent_br
from tempest_common.money.currency import format_quantity_br as format_quantity_br
from tempest_common.money.currency import parse_currency_br as parse_currency_br
from tempest_common.money.currency import quantize_money as quantize_money
from tempest_common.money.fees import BASIS_POINTS_PER_UNIT as BASIS_POINTS_PER_UNIT
from tempest_common.money.fees import OPENPIX_FEE_TIERS as OPENPIX_FEE_TIERS
from tempest_common.money.fees import NetSplit as NetSplit
from tempest_common.money.fees import OpenPixFeeTiers as OpenPixFeeTiers
from tempest_common.money.fees import openpix_fee_cents as openpix_fee_cents
from tempest_common.money.fees import split_net as split_net

__all__: list[str] = [
    "BASIS_POINTS_PER_UNIT",
    "CENT",
    "HUNDRED",
    "OPENPIX_FEE_TIERS",
    "NetSplit",
    "OpenPixFeeTiers",
    "allocate_cents",
    "format_currency_br",
    "format_percent_br",
    "format_quantity_br",
    "openpix_fee_cents",
    "parse_currency_br",
    "quantize_money",
    "split_net",
]
