"""Local calendar day, local clock and calendar keys, from an explicit zone.

A database keeps UTC; a filter of "today", a due date and a printed receipt
follow the clock of whoever reads them. Between 21:00 and midnight in
``America/Sao_Paulo`` the UTC date is already the next one, so taking the date
of the UTC value answers the wrong day without failing.

Every function here is pure: the instant and the zone are arguments, and
nothing reads the clock. A naive ``datetime`` is read as UTC, as in
:func:`~tempest_common.utils.to_utc`. A zone is a :class:`zoneinfo.ZoneInfo`
or its IANA key; the package depends on ``tzdata``, so a key resolves in an
image whose system has no time zone database.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from tempest_common.errors import ValidationValueError
from tempest_common.utils.datetime import to_utc


def _resolve_timezone(timezone: ZoneInfo | str) -> ZoneInfo:
    """Turn an IANA key into its zone, with one error for every bad key.

    ``ZoneInfo`` reports a bad key in several unrelated ways: a
    ``KeyError`` subclass for an unknown one, ``ValueError`` for an empty or
    malformed one, ``IsADirectoryError`` for ``"America"``.

    Args:
        timezone (ZoneInfo | str): The zone, or its IANA key.

    Returns:
        ZoneInfo: The zone.

    Raises:
        ValidationValueError: ``INVALID_TIMEZONE`` when the key names no zone.
    """
    if isinstance(timezone, ZoneInfo):
        return timezone
    try:
        return ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValidationValueError(
            "INVALID_TIMEZONE",
            f"invalid timezone: {timezone!r}; "
            "use an IANA key such as 'America/Sao_Paulo'",
            params={"value": timezone},
        ) from exc


def _require_calendar_day(day: date) -> date:
    """Refuse a ``datetime`` where a calendar day is expected.

    ``datetime`` is a subclass of ``date``, so a type checker accepts it, and
    the key of a UTC instant is the wrong one near local midnight.

    Args:
        day (date): The value received.

    Returns:
        date: ``day``, unchanged.

    Raises:
        TypeError: When ``day`` is a ``datetime``.
    """
    if isinstance(day, datetime):
        raise TypeError(
            "expected a date, got a datetime; "
            "take the local day first with local_date(at, timezone)"
        )
    return day


def to_local(at: datetime, timezone: ZoneInfo | str) -> datetime:
    """Convert an instant to the clock of a zone.

    Args:
        at (datetime): The instant. Naive values are read as UTC.
        timezone (ZoneInfo | str): The zone, or its IANA key.

    Returns:
        datetime: The same instant, aware, in ``timezone``.

    Raises:
        ValidationValueError: ``INVALID_TIMEZONE`` when the key names no zone.
    """
    return to_utc(at).astimezone(_resolve_timezone(timezone))


def local_date(at: datetime, timezone: ZoneInfo | str) -> date:
    """Return the calendar day an instant falls on in a zone.

    Args:
        at (datetime): The instant. Naive values are read as UTC.
        timezone (ZoneInfo | str): The zone, or its IANA key.

    Returns:
        date: The local day.

    Raises:
        ValidationValueError: ``INVALID_TIMEZONE`` when the key names no zone.

    Examples:
        >>> local_date(datetime(2026, 8, 23, 2, 30), "America/Sao_Paulo")
        datetime.date(2026, 8, 22)
    """
    return to_local(at, timezone).date()


def local_day_start(day: date, timezone: ZoneInfo | str) -> datetime:
    """Return the first instant of a local day, in UTC.

    When daylight saving skips midnight, the day starts at the transition:
    2018-11-04 in ``America/Sao_Paulo`` starts at 01:00 local.

    Args:
        day (date): The local calendar day.
        timezone (ZoneInfo | str): The zone, or its IANA key.

    Returns:
        datetime: The aware UTC instant.

    Raises:
        TypeError: When ``day`` is a ``datetime``.
        ValidationValueError: ``INVALID_TIMEZONE`` when the key names no zone.
    """
    midnight = datetime.combine(
        _require_calendar_day(day),
        time.min,
        tzinfo=_resolve_timezone(timezone),
    )
    return midnight.astimezone(UTC)


def local_day_end(day: date, timezone: ZoneInfo | str) -> datetime:
    """Return the exclusive end of a local day, in UTC.

    It is the start of the next local day, so ``start <= at < end`` covers
    the day whether it has 23, 24 or 25 hours, and two consecutive days share
    no instant.

    Args:
        day (date): The local calendar day.
        timezone (ZoneInfo | str): The zone, or its IANA key.

    Returns:
        datetime: The aware UTC instant.

    Raises:
        TypeError: When ``day`` is a ``datetime``.
        ValidationValueError: ``INVALID_TIMEZONE`` when the key names no zone.
    """
    return local_day_start(_require_calendar_day(day) + timedelta(days=1), timezone)


def month_key(day: date) -> str:
    """Return the ``YYYY-MM`` key of a day's month.

    Args:
        day (date): The calendar day, already local.

    Returns:
        str: The key, which sorts in calendar order.

    Raises:
        TypeError: When ``day`` is a ``datetime``.

    Examples:
        >>> month_key(date(2026, 8, 22))
        '2026-08'
    """
    checked = _require_calendar_day(day)
    return f"{checked.year:04d}-{checked.month:02d}"


def iso_week_key(day: date) -> str:
    """Return the ``YYYY-Www`` key of a day's ISO 8601 week.

    The year is the ISO one, which differs from the calendar year around the
    turn of the year: 2027-01-01 belongs to ``2026-W53``.

    Args:
        day (date): The calendar day, already local.

    Returns:
        str: The key, which sorts in calendar order.

    Raises:
        TypeError: When ``day`` is a ``datetime``.

    Examples:
        >>> iso_week_key(date(2027, 1, 1))
        '2026-W53'
    """
    iso = _require_calendar_day(day).isocalendar()
    return f"{iso.year:04d}-W{iso.week:02d}"


def format_local_date(at: datetime, timezone: ZoneInfo | str) -> str:
    """Write the local day of an instant as ``DD/MM/YYYY``.

    Args:
        at (datetime): The instant. Naive values are read as UTC.
        timezone (ZoneInfo | str): The zone, or its IANA key.

    Returns:
        str: The day, such as ``22/08/2026``.

    Raises:
        ValidationValueError: ``INVALID_TIMEZONE`` when the key names no zone.
    """
    local = to_local(at, timezone)
    return f"{local:%d/%m}/{local.year:04d}"


def format_local_time(at: datetime, timezone: ZoneInfo | str) -> str:
    """Write the local clock of an instant as ``HH:MM``, on 24 hours.

    Args:
        at (datetime): The instant. Naive values are read as UTC.
        timezone (ZoneInfo | str): The zone, or its IANA key.

    Returns:
        str: The time, such as ``21:00``.

    Raises:
        ValidationValueError: ``INVALID_TIMEZONE`` when the key names no zone.
    """
    return f"{to_local(at, timezone):%H:%M}"


def format_local_datetime(at: datetime, timezone: ZoneInfo | str) -> str:
    """Write an instant as ``DD/MM/YYYY HH:MM`` on the local clock.

    Args:
        at (datetime): The instant. Naive values are read as UTC.
        timezone (ZoneInfo | str): The zone, or its IANA key.

    Returns:
        str: Day and time, such as ``22/08/2026 21:00``.

    Raises:
        ValidationValueError: ``INVALID_TIMEZONE`` when the key names no zone.
    """
    return f"{format_local_date(at, timezone)} {format_local_time(at, timezone)}"


__all__: list[str] = [
    "format_local_date",
    "format_local_datetime",
    "format_local_time",
    "iso_week_key",
    "local_date",
    "local_day_end",
    "local_day_start",
    "month_key",
    "to_local",
]
