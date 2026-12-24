"""Tests for :mod:`tempest_common.streak`."""

from __future__ import annotations

import random
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from tempest_common.streak import (
    StreakState,
    advance_streak,
    calendar_days_between,
    effective_streak,
    forgive_missed_days,
    replay_streak,
)
from tempest_common.utils import month_key


def aug(day: int) -> date:
    """Return a day of August 2026.

    Args:
        day (int): The day of the month.

    Returns:
        date: The day.
    """
    return date(2026, 8, day)


FIVE_DAYS: StreakState = StreakState(
    current_days=5, longest_days=9, last_day=aug(10), forgiven_by_month={}
)


class TestStreakState:
    """The value a service stores."""

    def test_the_default_is_an_empty_streak(self) -> None:
        state = StreakState()
        assert (state.current_days, state.longest_days, state.last_day) == (0, 0, None)
        assert state.forgiven_by_month == {}

    def test_it_is_frozen(self) -> None:
        with pytest.raises(ValidationError, match="frozen"):
            FIVE_DAYS.current_days = 6

    def test_it_goes_through_json(self) -> None:
        state = FIVE_DAYS.model_copy(update={"forgiven_by_month": {"2026-08": 2}})
        assert StreakState.model_validate_json(state.model_dump_json()) == state

    def test_it_reads_an_orm_row(self) -> None:
        row = SimpleNamespace(
            id=1,
            current_days=5,
            longest_days=9,
            last_day=aug(10),
            forgiven_by_month={},
        )
        assert StreakState.model_validate(row) == FIVE_DAYS

    @pytest.mark.parametrize("key", ["2026-8", "2026-13", "08/2026", "2026-08-01"])
    def test_a_key_that_is_not_a_month_is_refused(self, key: str) -> None:
        with pytest.raises(ValidationError):
            StreakState(forgiven_by_month={key: 1})


class TestAdvance:
    """One active day at a time."""

    def test_the_first_day(self) -> None:
        state = advance_streak(StreakState(), aug(1), [date(2026, 7, 1)])
        assert state == StreakState(current_days=1, longest_days=1, last_day=aug(1))

    def test_the_next_day(self) -> None:
        state = advance_streak(FIVE_DAYS, aug(11))
        assert (state.current_days, state.longest_days) == (6, 9)
        assert state.last_day == aug(11)

    @pytest.mark.parametrize("day", [aug(10), aug(9), aug(1)])
    def test_a_repeated_or_late_day_changes_nothing(self, day: date) -> None:
        assert advance_streak(FIVE_DAYS, day, [aug(9)], monthly_limit=9) is FIVE_DAYS

    def test_neutral_days_do_not_break_the_streak(self) -> None:
        state = advance_streak(FIVE_DAYS, aug(14), missed_days=[])
        assert state.current_days == 6
        assert state.forgiven_by_month == {}

    def test_a_forgiven_gap_goes_on_without_counting_the_gap(self) -> None:
        state = advance_streak(FIVE_DAYS, aug(13), [aug(11), aug(12)], monthly_limit=2)
        assert state.current_days == 6
        assert state.forgiven_by_month == {"2026-08": 2}

    def test_a_gap_over_the_limit_restarts_and_spends_nothing(self) -> None:
        start = FIVE_DAYS.model_copy(update={"forgiven_by_month": {"2026-08": 1}})
        state = advance_streak(start, aug(13), [aug(11), aug(12)], monthly_limit=2)
        assert (state.current_days, state.longest_days) == (1, 9)
        assert state.last_day == aug(13)
        assert state.forgiven_by_month == {"2026-08": 1}

    def test_zero_turns_forgiveness_off(self) -> None:
        assert advance_streak(FIVE_DAYS, aug(12), [aug(11)]).current_days == 1

    def test_the_record_follows_the_current_streak(self) -> None:
        state = StreakState(current_days=9, longest_days=9, last_day=aug(10))
        assert advance_streak(state, aug(11)).longest_days == 10

    def test_a_gap_over_the_turn_of_the_month_charges_each_month(self) -> None:
        start = StreakState(
            current_days=3,
            longest_days=3,
            last_day=aug(30),
            forgiven_by_month={"2026-08": 1},
        )
        gap = [aug(31), date(2026, 9, 1)]
        state = advance_streak(start, date(2026, 9, 2), gap, monthly_limit=2)
        assert state.current_days == 4
        assert state.forgiven_by_month == {"2026-08": 2, "2026-09": 1}
        assert (
            advance_streak(start, date(2026, 9, 2), gap, monthly_limit=1).current_days
            == 1
        )

    def test_the_allowance_is_new_in_a_new_month(self) -> None:
        start = StreakState(
            current_days=3,
            longest_days=3,
            last_day=date(2026, 9, 1),
            forgiven_by_month={"2026-08": 2},
        )
        state = advance_streak(
            start, date(2026, 9, 3), [date(2026, 9, 2)], monthly_limit=2
        )
        assert state.forgiven_by_month == {"2026-08": 2, "2026-09": 1}

    def test_missed_days_outside_the_interval_are_ignored(self) -> None:
        outside = [aug(1), aug(10), aug(12), aug(20)]
        assert advance_streak(FIVE_DAYS, aug(12), outside).current_days == 6

    def test_the_received_state_is_not_changed(self) -> None:
        before = FIVE_DAYS.model_dump()
        advance_streak(FIVE_DAYS, aug(12), [aug(11)], monthly_limit=1)
        assert FIVE_DAYS.model_dump() == before


class TestForgive:
    """All the missed days, or none."""

    def test_repeated_days_count_once(self) -> None:
        spent = forgive_missed_days({}, [aug(1), aug(1)], monthly_limit=1)
        assert spent == {"2026-08": 1}

    def test_nothing_missed_keeps_the_counter(self) -> None:
        assert forgive_missed_days({"2026-08": 3}, [], monthly_limit=0) == {
            "2026-08": 3
        }

    def test_over_the_limit_is_none(self) -> None:
        assert forgive_missed_days({"2026-08": 1}, [aug(1)], monthly_limit=1) is None

    def test_the_received_counter_is_not_changed(self) -> None:
        counter = {"2026-08": 1}
        forgive_missed_days(counter, [aug(1)], monthly_limit=5)
        assert counter == {"2026-08": 1}

    def test_a_negative_limit_is_refused(self) -> None:
        with pytest.raises(ValueError, match="monthly_limit"):
            forgive_missed_days({}, [], monthly_limit=-1)

    def test_a_datetime_is_refused(self) -> None:
        with pytest.raises(TypeError, match="local_date"):
            forgive_missed_days({}, [datetime(2026, 8, 1, tzinfo=UTC)], monthly_limit=1)


class TestReplay:
    """The whole history, in any order."""

    def test_no_day_is_an_empty_state(self) -> None:
        assert replay_streak([]) == StreakState()

    def test_any_order_and_repetition_give_the_same_state(self) -> None:
        shuffler = random.Random(1195)
        start = date(2026, 7, 1)
        for _ in range(50):
            period = [start + timedelta(days=step) for step in range(90)]
            active = shuffler.sample(period, 70)
            missed = [day for day in period if day not in active]
            expected = replay_streak(sorted(active), missed, monthly_limit=5)
            shuffled = [*active, *active[:20]]
            shuffler.shuffle(shuffled)
            shuffler.shuffle(missed)
            assert replay_streak(shuffled, missed, monthly_limit=5) == expected

    def test_it_agrees_with_advancing_day_by_day(self) -> None:
        active = [aug(1), aug(2), aug(4), aug(5), aug(9), aug(10)]
        missed = [aug(3), aug(6), aug(7), aug(8)]
        state = StreakState()
        for day in active:
            state = advance_streak(state, day, missed, monthly_limit=2)
        assert state == replay_streak(active, missed, monthly_limit=2)
        assert (state.current_days, state.longest_days) == (2, 4)
        assert state.forgiven_by_month == {"2026-08": 1}

    def test_a_late_day_gives_its_forgiveness_back(self) -> None:
        missed = [aug(2)]
        before = replay_streak([aug(1), aug(3)], missed, monthly_limit=1)
        after = replay_streak([aug(1), aug(3), aug(2)], missed, monthly_limit=1)
        assert (before.current_days, before.forgiven_by_month) == (2, {"2026-08": 1})
        assert (after.current_days, after.forgiven_by_month) == (3, {})


class TestEffective:
    """What the screen shows today."""

    @pytest.mark.parametrize("today", [aug(9), aug(10), aug(11)])
    def test_today_is_not_missed_yet(self, today: date) -> None:
        assert effective_streak(FIVE_DAYS, today, [aug(11)]) == 5

    def test_a_lost_streak_is_zero(self) -> None:
        assert effective_streak(FIVE_DAYS, aug(12), [aug(11)]) == 0

    def test_a_forgivable_gap_still_shows_and_spends_nothing(self) -> None:
        shown = effective_streak(FIVE_DAYS, aug(12), [aug(11)], monthly_limit=1)
        assert shown == 5
        assert FIVE_DAYS.forgiven_by_month == {}

    def test_before_the_first_day(self) -> None:
        assert effective_streak(StreakState(), aug(1), [aug(1)]) == 0


class TestCalendarDaysBetween:
    """Both ends excluded."""

    def test_lists_the_gap(self) -> None:
        assert calendar_days_between(aug(30), date(2026, 9, 2)) == [
            aug(31),
            date(2026, 9, 1),
        ]

    @pytest.mark.parametrize("before", [aug(9), aug(10), aug(11)])
    def test_no_gap_is_empty(self, before: date) -> None:
        assert calendar_days_between(aug(10), before) == []


def test_a_list_of_forgiven_days_converts_to_the_counter() -> None:
    """The migration the recipe documents."""
    forgiven_days = [aug(3), aug(17), date(2026, 9, 1)]
    counter = dict(Counter(month_key(day) for day in forgiven_days))
    state = StreakState(
        current_days=4,
        longest_days=4,
        last_day=date(2026, 9, 2),
        forgiven_by_month=counter,
    )
    assert state.forgiven_by_month == {"2026-08": 2, "2026-09": 1}
