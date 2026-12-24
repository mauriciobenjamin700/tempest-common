"""Weighted division of an amount in integer cents."""

from __future__ import annotations

from collections.abc import Sequence


def allocate_cents(total_cents: int, weights: Sequence[int]) -> list[int]:
    """Divide an amount by weight without losing or creating a cent.

    Largest remainder method: each item takes its quota rounded down, and the
    cents left over go one by one to the items with the largest remainder. A
    tie goes to the earlier item, so the same input always gives the same
    result, on any run.

    Args:
        total_cents (int): The amount, in cents.
        weights (Sequence[int]): One weight per item, such as the price of
            each item of a batch charge. Only their proportion matters.

    Returns:
        list[int]: One share per weight, in the same order, adding up to
        ``total_cents``. A weight of zero gets zero.

    Raises:
        ValueError: If ``total_cents`` or any weight is negative, or no
            weight is positive.
    """
    if total_cents < 0:
        raise ValueError("total_cents must not be negative")
    if any(weight < 0 for weight in weights):
        raise ValueError("weights must not be negative")
    weight_sum = sum(weights)
    if weight_sum == 0:
        raise ValueError("at least one weight must be positive")
    quotas = [divmod(total_cents * weight, weight_sum) for weight in weights]
    shares = [share for share, _ in quotas]
    by_remainder = sorted(range(len(quotas)), key=lambda index: -quotas[index][1])
    for index in by_remainder[: total_cents - sum(shares)]:
        shares[index] += 1
    return shares


__all__: list[str] = [
    "allocate_cents",
]
