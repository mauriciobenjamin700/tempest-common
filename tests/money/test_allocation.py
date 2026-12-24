"""``allocate_cents`` (tempest-fastapi-sdk#1214)."""

from __future__ import annotations

import itertools
import random
from fractions import Fraction

import pytest

from tempest_common.money import allocate_cents


@pytest.mark.parametrize(
    ("total_cents", "weights", "shares"),
    [
        (100, [1, 1, 1], [34, 33, 33]),
        (101, [1, 1, 1], [34, 34, 33]),
        (100, [1, 2], [33, 67]),
        (10, [3, 3, 3, 1], [3, 3, 3, 1]),
        (1, [1, 1], [1, 0]),
        (1, [1, 2], [0, 1]),
        (2, [1, 1, 1], [1, 1, 0]),
        (100, [0, 1, 0, 1, 0], [0, 50, 0, 50, 0]),
        (1, [0, 0, 5], [0, 0, 1]),
        (0, [1, 2, 3], [0, 0, 0]),
        (999, [7], [999]),
        (99, [5_000, 2_500, 2_500], [49, 25, 25]),
    ],
)
def test_table(total_cents: int, weights: list[int], shares: list[int]) -> None:
    assert allocate_cents(total_cents, weights) == shares


def test_properties_on_random_inputs() -> None:
    """The sum closes, zero gets zero, and no share is a cent off its quota."""
    rng = random.Random(1214)
    for _ in range(5_000):
        total = rng.choice([rng.randrange(200), rng.randrange(10**9)])
        top = rng.choice([3, 100, 10**7])
        weights = [rng.randrange(top) for _ in range(rng.randrange(1, 30))]
        weights[rng.randrange(len(weights))] += 1
        shares = allocate_cents(total, weights)
        quotas = [Fraction(total * weight, sum(weights)) for weight in weights]
        assert sum(shares) == total
        assert len(shares) == len(weights)
        for share, quota, weight in zip(shares, quotas, weights, strict=True):
            assert abs(share - quota) < 1
            assert weight or share == 0
        assert allocate_cents(total, tuple(weights)) == shares


def test_a_heavier_item_never_gets_less() -> None:
    rng = random.Random(7)
    for _ in range(1_000):
        weights = [rng.randrange(1, 50) for _ in range(rng.randrange(2, 12))]
        shares = allocate_cents(rng.randrange(5_000), weights)
        pairs = sorted(zip(weights, shares, strict=True))
        for (light, small), (heavy, big) in itertools.pairwise(pairs):
            assert light == heavy or small <= big


def test_huge_amounts_stay_exact() -> None:
    total = 10**30 + 1
    assert allocate_cents(total, [1, 1]) == [total // 2 + 1, total // 2]


@pytest.mark.parametrize(
    ("total_cents", "weights", "message"),
    [
        (-1, [1], "total_cents must not be negative"),
        (100, [], "at least one weight must be positive"),
        (100, [0, 0], "at least one weight must be positive"),
        (0, [0], "at least one weight must be positive"),
        (100, [1, -1], "weights must not be negative"),
        (100, [-1, -2], "weights must not be negative"),
    ],
)
def test_refuses(total_cents: int, weights: list[int], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        allocate_cents(total_cents, weights)
