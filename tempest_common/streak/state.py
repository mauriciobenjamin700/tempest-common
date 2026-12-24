"""The streak state and the pure functions that move it.

Nothing here reads the clock or a database. The caller passes local calendar
days (:func:`~tempest_common.utils.local_date`) and the days it considers
missed: which days are neutral (a day off, a waiver) is a rule of each
product, so they simply do not appear among the missed ones.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from typing import Annotated

from pydantic import ConfigDict, Field, StringConstraints

from tempest_common.fields import NonNegativeIntField
from tempest_common.schemas import BaseSchema
from tempest_common.utils import month_key

MonthKeyField = Annotated[
    str,
    StringConstraints(pattern=r"^\d{4}-(?:0[1-9]|1[0-2])$"),
]
"""A ``YYYY-MM`` key, as :func:`~tempest_common.utils.month_key` writes it."""


class StreakState(BaseSchema):
    """Everything a streak needs to go on, frozen.

    It holds values a table row or a JSON document can keep, and
    ``from_attributes`` reads it back from an ORM row with the same names. The
    functions of this module return a new state and never change the one they
    receive.

    Attributes:
        current_days (int): Active days in the running streak. Forgiven and
            neutral days do not count.
        longest_days (int): The highest ``current_days`` ever reached.
        last_day (date | None): The last active day, ``None`` before the
            first one.
        forgiven_by_month (dict[str, int]): Missed days forgiven, counted
            under the :func:`~tempest_common.utils.month_key` of the day that
            was missed. A month without any is absent.
    """

    model_config = ConfigDict(frozen=True)

    current_days: NonNegativeIntField = 0
    longest_days: NonNegativeIntField = 0
    last_day: date | None = None
    forgiven_by_month: dict[MonthKeyField, NonNegativeIntField] = Field(
        default_factory=dict
    )


def calendar_days_between(after: date, before: date) -> list[date]:
    """List the days strictly between two days.

    The starting point for the missed days of a product: remove the neutral
    ones from it.

    Args:
        after (date): The earlier day, excluded.
        before (date): The later day, excluded.

    Returns:
        list[date]: The days in order, ``[]`` when there is none.
    """
    return [after + timedelta(days=step) for step in range(1, (before - after).days)]


def forgive_missed_days(
    forgiven_by_month: Mapping[str, int],
    missed_days: Iterable[date],
    *,
    monthly_limit: int,
) -> dict[str, int] | None:
    """Spend forgiveness on every missed day, or on none.

    Each day is charged to its own month, so an absence from August 31 to
    September 1 takes one from each. When any month goes over the limit the
    streak is lost anyway, so nothing is spent.

    Args:
        forgiven_by_month (Mapping[str, int]): Days already forgiven, by
            :func:`~tempest_common.utils.month_key`.
        missed_days (Iterable[date]): The missed days. Repeated ones count
            once.
        monthly_limit (int): Days that can be forgiven per month. ``0``
            turns forgiveness off.

    Returns:
        dict[str, int] | None: The updated counter, or ``None`` when the
        absence does not fit the limit.

    Raises:
        ValueError: When ``monthly_limit`` is negative.
    """
    if monthly_limit < 0:
        raise ValueError(f"monthly_limit must be 0 or more, got {monthly_limit}")
    updated: dict[str, int] = dict(forgiven_by_month)
    for month, days in Counter(month_key(day) for day in set(missed_days)).items():
        spent = updated.get(month, 0) + days
        if spent > monthly_limit:
            return None
        updated[month] = spent
    return updated


def _missed_between(
    missed_days: Iterable[date], after: date | None, before: date
) -> list[date]:
    """Keep the missed days that fall strictly between two active days.

    Args:
        missed_days (Iterable[date]): Any missed days.
        after (date | None): The last active day, ``None`` when there is
            none: nothing was missed before the first day.
        before (date): The day being looked at.

    Returns:
        list[date]: The days that matter for this step.
    """
    if after is None:
        return []
    return [day for day in missed_days if after < day < before]


def advance_streak(
    state: StreakState,
    day: date,
    missed_days: Iterable[date] = (),
    *,
    monthly_limit: int = 0,
) -> StreakState:
    """Count one active day.

    A day equal to or before ``state.last_day`` changes nothing, so a repeated
    event is harmless. A late one is ignored too: rebuild the history with
    :func:`replay_streak` to have it counted.

    The streak goes on when every missed day is forgiven, and starts again at
    1 when they do not fit the limit; a broken streak spends no forgiveness.

    Args:
        state (StreakState): The state before the day.
        day (date): The active day, local.
        missed_days (Iterable[date]): The days missed, already without the
            neutral ones. Only those strictly between ``state.last_day`` and
            ``day`` are looked at.
        monthly_limit (int): Days that can be forgiven per month. ``0``
            turns forgiveness off.

    Returns:
        StreakState: The new state, or ``state`` itself when nothing changed.

    Raises:
        ValueError: When ``monthly_limit`` is negative.
    """
    if state.last_day is not None and day <= state.last_day:
        return state
    forgiven = forgive_missed_days(
        state.forgiven_by_month,
        _missed_between(missed_days, state.last_day, day),
        monthly_limit=monthly_limit,
    )
    current = 1 if forgiven is None else state.current_days + 1
    return StreakState(
        current_days=current,
        longest_days=max(state.longest_days, current),
        last_day=day,
        forgiven_by_month=state.forgiven_by_month if forgiven is None else forgiven,
    )


def replay_streak(
    active_days: Iterable[date],
    missed_days: Iterable[date] = (),
    *,
    monthly_limit: int = 0,
) -> StreakState:
    """Rebuild the state from the whole history.

    For when activity arrives for a day already passed. The order and the
    repetition of the days do not matter.

    Args:
        active_days (Iterable[date]): Every active day.
        missed_days (Iterable[date]): Every missed day of the period, already
            without the neutral ones. One that is also in ``active_days``
            was not missed and is ignored.
        monthly_limit (int): Days that can be forgiven per month, the same
            for the whole history. ``0`` turns forgiveness off.

    Returns:
        StreakState: The rebuilt state, empty when there is no active day.

    Raises:
        ValueError: When ``monthly_limit`` is negative.
    """
    missed: list[date] = sorted(set(missed_days))
    state = StreakState()
    for day in sorted(set(active_days)):
        since = 0 if state.last_day is None else bisect_right(missed, state.last_day)
        state = advance_streak(
            state,
            day,
            missed[since : bisect_left(missed, day)],
            monthly_limit=monthly_limit,
        )
    return state


def effective_streak(
    state: StreakState,
    today: date,
    missed_days: Iterable[date] = (),
    *,
    monthly_limit: int = 0,
) -> int:
    """Answer the streak to show today, spending nothing.

    ``state.current_days`` is only updated by an active day, so it keeps the
    old number after the streak is lost. This one says ``0`` from the moment
    the missed days no longer fit the limit. ``today`` itself is not missed
    while it lasts.

    Args:
        state (StreakState): The stored state.
        today (date): The current local day.
        missed_days (Iterable[date]): The days missed, already without the
            neutral ones. Only those strictly between ``state.last_day`` and
            ``today`` are looked at.
        monthly_limit (int): Days that can be forgiven per month.

    Returns:
        int: ``state.current_days`` while the streak can still go on, ``0``
        otherwise.

    Raises:
        ValueError: When ``monthly_limit`` is negative.
    """
    forgiven = forgive_missed_days(
        state.forgiven_by_month,
        _missed_between(missed_days, state.last_day, today),
        monthly_limit=monthly_limit,
    )
    return 0 if forgiven is None else state.current_days


__all__: list[str] = [
    "StreakState",
    "advance_streak",
    "calendar_days_between",
    "effective_streak",
    "forgive_missed_days",
    "replay_streak",
]
