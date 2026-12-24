"""Tests for the shared vocabulary and for what importing the package loads."""

from __future__ import annotations

import subprocess
import sys

import pytest

from tempest_common.alerts import AppErrorSeverityEnum


@pytest.mark.parametrize(
    ("severity", "minimum", "expected"),
    [
        (AppErrorSeverityEnum.FATAL, AppErrorSeverityEnum.ERROR, True),
        (AppErrorSeverityEnum.ERROR, AppErrorSeverityEnum.ERROR, True),
        (AppErrorSeverityEnum.WARNING, AppErrorSeverityEnum.ERROR, False),
        (AppErrorSeverityEnum.INFO, AppErrorSeverityEnum.FATAL, False),
    ],
)
def test_at_least_compares_by_position(
    severity: AppErrorSeverityEnum, minimum: AppErrorSeverityEnum, expected: bool
) -> None:
    """The order is ``info < warning < error < fatal``."""
    assert severity.at_least(minimum) is expected


def test_the_import_loads_no_framework() -> None:
    """A child interpreter finds no framework and no Redis client loaded."""
    names = ("fastapi", "starlette", "sqlalchemy", "tempest_fastapi_sdk", "redis")
    code = (
        "import tempest_common.alerts, sys; "
        f"print([name for name in {names!r} if name in sys.modules])"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]"
