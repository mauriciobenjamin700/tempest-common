"""Tests for the local calendar helpers of :mod:`tempest_common.utils`."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from tempest_common.errors import ValidationValueError
from tempest_common.i18n import default_message_catalog
from tempest_common.utils import (
    format_local_date,
    format_local_datetime,
    format_local_time,
    iso_week_key,
    local_date,
    local_day_end,
    local_day_start,
    month_key,
    to_local,
)

SAO_PAULO: str = "America/Sao_Paulo"


class TestToLocal:
    """The same instant, on the clock of the zone."""

    def test_converts_an_aware_value(self) -> None:
        local = to_local(datetime(2026, 8, 23, 0, 0, tzinfo=UTC), SAO_PAULO)
        assert local.isoformat() == "2026-08-22T21:00:00-03:00"

    def test_a_naive_value_is_read_as_utc(self) -> None:
        naive = datetime(2026, 8, 23, 0, 0)
        assert to_local(naive, SAO_PAULO) == to_local(
            naive.replace(tzinfo=UTC), SAO_PAULO
        )

    def test_a_value_in_another_zone_keeps_the_instant(self) -> None:
        at = datetime(2026, 8, 22, 21, 0, tzinfo=timezone(timedelta(hours=-3)))
        local = to_local(at, "America/Rio_Branco")
        assert local == at
        assert (local.hour, local.minute) == (19, 0)

    def test_a_zone_object_and_its_key_agree(self) -> None:
        at = datetime(2026, 8, 23, 0, 0, tzinfo=UTC)
        assert to_local(at, ZoneInfo(SAO_PAULO)) == to_local(at, SAO_PAULO)


class TestLocalDate:
    """Near local midnight the local day is not the UTC day."""

    def test_2330_in_sao_paulo_is_still_the_local_day(self) -> None:
        at = datetime(2026, 8, 23, 2, 30, tzinfo=UTC)
        assert at.date() == date(2026, 8, 23)
        assert local_date(at, SAO_PAULO) == date(2026, 8, 22)

    def test_the_day_follows_the_zone(self) -> None:
        at = datetime(2026, 8, 23, 3, 30, tzinfo=UTC)
        assert local_date(at, SAO_PAULO) == date(2026, 8, 23)
        assert local_date(at, "America/Cuiaba") == date(2026, 8, 22)


class TestLocalDayBounds:
    """Start inclusive, end exclusive, both in UTC."""

    def test_an_ordinary_day(self) -> None:
        day = date(2026, 8, 22)
        assert local_day_start(day, SAO_PAULO) == datetime(2026, 8, 22, 3, tzinfo=UTC)
        assert local_day_end(day, SAO_PAULO) == datetime(2026, 8, 23, 3, tzinfo=UTC)

    def test_the_result_is_in_utc(self) -> None:
        assert local_day_start(date(2026, 8, 22), SAO_PAULO).tzinfo is UTC
        assert local_day_end(date(2026, 8, 22), SAO_PAULO).tzinfo is UTC

    def test_a_23_hour_day_that_skips_midnight(self) -> None:
        day = date(2018, 11, 4)
        start = local_day_start(day, SAO_PAULO)
        assert start == datetime(2018, 11, 4, 3, tzinfo=UTC)
        assert to_local(start, SAO_PAULO).hour == 1
        assert local_day_end(day, SAO_PAULO) - start == timedelta(hours=23)

    def test_a_25_hour_day(self) -> None:
        day = date(2018, 2, 17)
        start = local_day_start(day, SAO_PAULO)
        assert start == datetime(2018, 2, 17, 2, tzinfo=UTC)
        assert local_day_end(day, SAO_PAULO) - start == timedelta(hours=25)

    def test_a_23_and_a_25_hour_day_changing_after_midnight(self) -> None:
        for day, hours in ((date(2026, 3, 8), 23), (date(2026, 11, 1), 25)):
            length = local_day_end(day, "America/New_York") - local_day_start(
                day, "America/New_York"
            )
            assert length == timedelta(hours=hours)

    def test_a_repeated_midnight_starts_at_the_first_one(self) -> None:
        start = local_day_start(date(2026, 11, 1), "America/Havana")
        assert start == datetime(2026, 11, 1, 4, tzinfo=UTC)

    @pytest.mark.parametrize(
        "zone",
        [SAO_PAULO, "America/New_York", "America/Havana", "Asia/Kathmandu"],
    )
    def test_the_bounds_agree_with_local_date(self, zone: str) -> None:
        second = timedelta(seconds=1)
        day = date(2017, 1, 1)
        while day < date(2019, 1, 1):
            start = local_day_start(day, zone)
            end = local_day_end(day, zone)
            assert local_date(start, zone) == day
            assert local_date(start - second, zone) == day - timedelta(days=1)
            assert local_date(end - second, zone) == day
            assert local_date(end, zone) == day + timedelta(days=1)
            day += timedelta(days=1)


class TestKeys:
    """Month and ISO week keys."""

    def test_month_key(self) -> None:
        assert month_key(date(2026, 8, 22)) == "2026-08"
        assert month_key(date(2026, 12, 31)) == "2026-12"

    @pytest.mark.parametrize(
        ("day", "key"),
        [
            (date(2026, 8, 22), "2026-W34"),
            (date(2026, 1, 1), "2026-W01"),
            (date(2025, 12, 29), "2026-W01"),
            (date(2025, 12, 28), "2025-W52"),
            (date(2027, 1, 1), "2026-W53"),
            (date(2027, 1, 3), "2026-W53"),
            (date(2027, 1, 4), "2027-W01"),
        ],
    )
    def test_iso_week_key_around_the_turn_of_the_year(
        self, day: date, key: str
    ) -> None:
        assert iso_week_key(day) == key

    def test_keys_sort_in_calendar_order(self) -> None:
        days = [date(2025, 12, 1) + timedelta(days=offset) for offset in range(800)]
        weeks = [iso_week_key(day) for day in days]
        months = [month_key(day) for day in days]
        assert weeks == sorted(weeks)
        assert months == sorted(months)

    def test_a_datetime_is_refused(self) -> None:
        at = datetime(2026, 9, 1, 1, 0, tzinfo=UTC)
        for call in (
            lambda: month_key(at),
            lambda: iso_week_key(at),
            lambda: local_day_start(at, SAO_PAULO),
            lambda: local_day_end(at, SAO_PAULO),
        ):
            with pytest.raises(TypeError, match="local_date"):
                call()
        assert month_key(local_date(at, SAO_PAULO)) == "2026-08"


class TestFormat:
    """What a receipt prints."""

    def test_an_event_at_21_in_brasilia_keeps_its_day(self) -> None:
        at = datetime(2026, 8, 23, 0, 0, tzinfo=UTC)
        assert format_local_date(at, SAO_PAULO) == "22/08/2026"
        assert format_local_time(at, SAO_PAULO) == "21:00"
        assert format_local_datetime(at, SAO_PAULO) == "22/08/2026 21:00"

    def test_a_year_below_1000_keeps_four_digits(self) -> None:
        at = datetime(5, 2, 3, 4, 5, tzinfo=UTC)
        assert format_local_datetime(at, "UTC") == "03/02/0005 04:05"


class TestInvalidTimezone:
    """Every bad key is the same error, whatever ``ZoneInfo`` raises."""

    @pytest.mark.parametrize(
        "key",
        ["Nope/Zone", "", "America", "../x", "/etc/passwd", "america/xyz", "x" * 300],
    )
    def test_raises_one_error_naming_the_key(self, key: str) -> None:
        with pytest.raises(ValidationValueError, match="invalid timezone") as caught:
            local_date(datetime(2026, 1, 1, tzinfo=UTC), key)
        assert caught.value.code == "INVALID_TIMEZONE"
        assert caught.value.params == {"value": key}
        assert repr(key) in str(caught.value)

    @pytest.mark.parametrize("locale", ["pt-BR", "en-US"])
    def test_the_catalog_translates_it(self, locale: str) -> None:
        message = default_message_catalog().resolve(
            "VALIDATION.INVALID_TIMEZONE", locale, {"value": "Nope/Zone"}
        )
        assert message is not None
        assert "Nope/Zone" in message


def test_a_key_resolves_without_a_system_database() -> None:
    """With an empty search path, the ``tzdata`` dependency answers."""
    code = (
        "import zoneinfo\n"
        "from datetime import UTC, datetime\n"
        "from tempest_common.utils import format_local_time\n"
        "assert zoneinfo.TZPATH == (), zoneinfo.TZPATH\n"
        "at = datetime(2026, 8, 23, tzinfo=UTC)\n"
        "print(format_local_time(at, 'America/Sao_Paulo'))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "PYTHONTZPATH": ""},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "21:00"
