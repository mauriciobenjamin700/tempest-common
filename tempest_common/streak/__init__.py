"""Streak of active days with monthly forgiveness, in pure functions.

:func:`advance_streak` counts a day, :func:`replay_streak` rebuilds the state
when a late one arrives, and :func:`effective_streak` answers what to show
today. No clock and no database: the caller stores :class:`StreakState` and
says which days were missed.
"""

from tempest_common.streak.state import StreakState as StreakState
from tempest_common.streak.state import advance_streak as advance_streak
from tempest_common.streak.state import calendar_days_between as calendar_days_between
from tempest_common.streak.state import effective_streak as effective_streak
from tempest_common.streak.state import forgive_missed_days as forgive_missed_days
from tempest_common.streak.state import replay_streak as replay_streak

__all__: list[str] = [
    "StreakState",
    "advance_streak",
    "calendar_days_between",
    "effective_streak",
    "forgive_missed_days",
    "replay_streak",
]
