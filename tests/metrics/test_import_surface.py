"""What importing :mod:`tempest_common.metrics` loads, and what it asks for."""

from __future__ import annotations

import builtins
import subprocess
import sys
from collections.abc import Mapping, Sequence

import pytest
from prometheus_client import CollectorRegistry

import tempest_common.metrics as metrics_package
from tempest_common.metrics import MetricsUtils, PrometheusSink
from tempest_common.metrics import system as system_module

HEAVY: tuple[str, ...] = (
    "fastapi",
    "starlette",
    "sqlalchemy",
    "tempest_fastapi_sdk",
    "redis",
    "httpx",
    "psutil",
    "pynvml",
    "prometheus_client",
    "opentelemetry",
)
"""Modules ``import tempest_common.metrics`` must not load."""


def test_the_import_loads_no_framework_nor_optional_dependency() -> None:
    """A child interpreter finds none of :data:`HEAVY` in ``sys.modules``."""
    code = (
        "import tempest_common.metrics, sys; "
        f"print([name for name in {HEAVY!r} if name in sys.modules])"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]"


def test_every_exported_name_resolves_and_is_listed() -> None:
    """Lazy names included: ``__all__`` resolves and ``dir()`` lists it."""
    listed = set(dir(metrics_package))
    for name in metrics_package.__all__:
        assert getattr(metrics_package, name) is not None
        assert name in listed


def test_metrics_utils_without_psutil_names_the_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The error says which extra of which package to install."""
    monkeypatch.setattr(system_module, "_psutil", None)
    with pytest.raises(ImportError) as caught:
        MetricsUtils.memory()
    assert "tempest-common[metrics]" in str(caught.value)
    assert "tempest-fastapi-sdk[metrics]" in str(caught.value)


def test_prometheus_sink_without_the_client_names_the_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The error says which extra of which package to install."""
    registry = CollectorRegistry()
    real_import = builtins.__import__

    def refuse(
        name: str,
        globals_: Mapping[str, object] | None = None,
        locals_: Mapping[str, object] | None = None,
        fromlist: Sequence[str] = (),
        level: int = 0,
    ) -> object:
        """Refuse ``prometheus_client`` and delegate everything else."""
        if name.split(".", 1)[0] == "prometheus_client":
            raise ImportError(name)
        return real_import(name, globals_, locals_, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", refuse)
    with pytest.raises(ImportError) as caught:
        PrometheusSink(registry)
    assert "tempest-common[prometheus]" in str(caught.value)
    assert "tempest-fastapi-sdk[prometheus]" in str(caught.value)
