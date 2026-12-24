"""Tests for :func:`tempest_common.utils.timezone_for_uf`."""

from __future__ import annotations

import subprocess
import sys
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tempest_common.br import UFEnum
from tempest_common.errors import ValidationValueError
from tempest_common.utils import format_local_time, timezone_for_uf

NOON_UTC: datetime = datetime(2026, 8, 22, 12, tzinfo=UTC)

BEHIND_UTC: dict[int, set[str]] = {
    5: {"AC"},
    4: {"AM", "MS", "MT", "RO", "RR"},
}
"""Units whose capital is not on UTC-3, by hours behind UTC."""


@pytest.mark.parametrize("uf", list(UFEnum))
def test_every_unit_has_the_offset_of_its_capital(uf: UFEnum) -> None:
    hours = next((h for h, ufs in BEHIND_UTC.items() if uf.value in ufs), 3)
    zone = timezone_for_uf(uf)
    assert isinstance(zone, ZoneInfo)
    assert NOON_UTC.astimezone(zone).utcoffset() == timedelta(hours=-hours)


def test_the_acronym_is_case_insensitive() -> None:
    assert timezone_for_uf(" mt ").key == "America/Cuiaba"
    assert timezone_for_uf(UFEnum.MT).key == "America/Cuiaba"


@pytest.mark.parametrize(
    ("uf", "capital", "other", "hours_apart"),
    [
        ("AM", "America/Manaus", "America/Eirunepe", 1),
        ("PA", "America/Belem", "America/Santarem", 0),
        ("PE", "America/Recife", "America/Noronha", -1),
    ],
)
def test_a_unit_with_two_zones_answers_the_capital(
    uf: str, capital: str, other: str, hours_apart: int
) -> None:
    zone = timezone_for_uf(uf)
    assert zone.key == capital
    capital_offset = NOON_UTC.astimezone(zone).utcoffset()
    other_offset = NOON_UTC.astimezone(ZoneInfo(other)).utcoffset()
    assert capital_offset is not None
    assert other_offset is not None
    assert capital_offset - other_offset == timedelta(hours=hours_apart)


def test_an_unknown_unit_raises() -> None:
    with pytest.raises(ValidationValueError) as caught:
        timezone_for_uf("XX")
    assert caught.value.code == "INVALID_UF"


def test_the_zone_feeds_the_formatters() -> None:
    assert format_local_time(NOON_UTC, timezone_for_uf("AC")) == "07:00"


def test_importing_utils_does_not_load_the_br_package() -> None:
    code = (
        "import sys\n"
        "import tempest_common.utils as utils\n"
        "assert 'tempest_common.br' not in sys.modules\n"
        "assert 'timezone_for_uf' in dir(utils)\n"
        "assert utils.timezone_for_uf('SP').key == 'America/Sao_Paulo'\n"
        "assert 'tempest_common.br' in sys.modules\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
