"""Guard: no module of the package imports a web framework or an ORM.

``tempest-common`` exists so ``tempest-agents`` and a Django project can use
the shared pieces without installing FastAPI or SQLAlchemy. A single
``from fastapi import ...`` anywhere -- at module level, or transitively
through another package module -- puts them back on every consumer.

Each module is imported in a fresh interpreter whose ``sys.meta_path`` starts
with a finder that refuses :data:`BLOCKED`, so an installed copy in the dev
environment cannot hide the import. The proof that it fires runs the same
probe against a synthetic module that imports ``fastapi``.

Blind spot: an import inside a function body runs only when the function is
called; the probe imports modules, it does not call them.
"""

from __future__ import annotations

import pkgutil
import subprocess
import sys
from pathlib import Path

import pytest

import tempest_common

ROOT: Path = Path(__file__).resolve().parent.parent

BLOCKED: tuple[str, ...] = (
    "fastapi",
    "starlette",
    "sqlalchemy",
    "alembic",
    "tempest_fastapi_sdk",
)
"""Top-level packages the probe refuses to import."""

PROBE: str = """
import importlib, importlib.abc, sys

BLOCKED = {blocked!r}

class Refuse(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".", 1)[0] in BLOCKED:
            raise ImportError(f"blocked framework import: {{name}}")
        return None

sys.meta_path.insert(0, Refuse())
importlib.import_module({module!r})
leaked = sorted(m for m in sys.modules if m.split(".", 1)[0] in BLOCKED)
assert not leaked, leaked
"""
"""Script run in the child interpreter; ``{module}`` is the one to import."""


def package_modules() -> list[str]:
    """List every module of the package, subpackages included.

    Returns:
        list[str]: Dotted names, sorted.
    """
    names: list[str] = ["tempest_common"]
    names.extend(
        info.name
        for info in pkgutil.walk_packages(
            tempest_common.__path__, prefix="tempest_common."
        )
    )
    return sorted(names)


def probe(
    module: str, *, extra_path: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Import ``module`` in a child interpreter with the frameworks blocked.

    Args:
        module (str): Dotted module name.
        extra_path (Path | None): Directory prepended to ``PYTHONPATH``.

    Returns:
        subprocess.CompletedProcess[str]: The finished child.
    """
    paths: list[str] = [str(ROOT)]
    if extra_path is not None:
        paths.insert(0, str(extra_path))
    return subprocess.run(
        [sys.executable, "-c", PROBE.format(blocked=BLOCKED, module=module)],
        env={"PYTHONPATH": ":".join(paths), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_walk_finds_every_subpackage() -> None:
    """The scan is not vacuous: every subpackage is in it."""
    modules = set(package_modules())
    for sub in (
        "schemas",
        "enums",
        "context",
        "http",
        "lifecycle",
        "text",
        "utils",
        "security",
        "introspection",
        "money",
        "media",
        "fields",
        "authz",
        "flags",
        "eventsourcing",
        "cache",
        "storage",
        "pdf",
        "slides",
        "spreadsheet",
        "email",
        "images",
        "testing",
        "share",
        "status",
        "streak",
        "metrics",
        "alerts",
    ):
        assert f"tempest_common.{sub}" in modules


@pytest.mark.parametrize("module", package_modules())
def test_module_imports_without_frameworks(module: str) -> None:
    """Every module imports with FastAPI, Starlette, SQLAlchemy and Alembic refused."""
    result = probe(module)
    assert result.returncode == 0, result.stderr


def test_the_guard_fires_on_a_framework_import(tmp_path: Path) -> None:
    """A module that does ``from fastapi import FastAPI`` fails the probe."""
    (tmp_path / "offender.py").write_text(
        "from fastapi import FastAPI\n", encoding="utf-8"
    )
    result = probe("offender", extra_path=tmp_path)
    assert result.returncode != 0
    assert "blocked framework import: fastapi" in result.stderr


def test_the_guard_fires_on_a_transitive_import(tmp_path: Path) -> None:
    """A module importing a module that imports SQLAlchemy fails too."""
    (tmp_path / "inner.py").write_text("import sqlalchemy.orm\n", encoding="utf-8")
    (tmp_path / "outer.py").write_text("import inner\n", encoding="utf-8")
    result = probe("outer", extra_path=tmp_path)
    assert result.returncode != 0
    assert "blocked framework import: sqlalchemy" in result.stderr
