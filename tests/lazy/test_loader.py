"""``load_lazy_attribute`` resolves, caches and refuses like eager imports did."""

from __future__ import annotations

import importlib
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tempest_common.lazy import load_lazy_attribute

PACKAGE: str = "lazy_probe_pkg"
"""Name of the throwaway package each test builds."""


@pytest.fixture
def probe_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Build a package with two submodules on ``sys.path``.

    Args:
        tmp_path (Path): Scratch directory holding the package.
        monkeypatch (pytest.MonkeyPatch): Restores ``sys.path`` afterwards.

    Yields:
        str: The package name.
    """
    root = tmp_path / PACKAGE
    root.mkdir()
    (root / "__init__.py").write_text("", encoding="utf-8")
    (root / "values.py").write_text("ANSWER: int = 42\n", encoding="utf-8")
    (root / "extra.py").write_text("FLAG: bool = True\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    yield PACKAGE
    for name in [m for m in sys.modules if m.split(".", 1)[0] == PACKAGE]:
        del sys.modules[name]


def test_a_mapped_name_loads_its_module_and_is_cached(probe_package: str) -> None:
    namespace: dict[str, object] = {}
    attributes = {"ANSWER": f"{probe_package}.values"}

    assert f"{probe_package}.values" not in sys.modules
    value = load_lazy_attribute(probe_package, "ANSWER", attributes, namespace)

    assert value == 42
    assert namespace == {"ANSWER": 42}
    assert f"{probe_package}.values" in sys.modules
    assert f"{probe_package}.extra" not in sys.modules


def test_an_unmapped_submodule_is_returned_without_caching(
    probe_package: str,
) -> None:
    namespace: dict[str, object] = {}

    module = load_lazy_attribute(probe_package, "extra", {}, namespace)

    assert module is sys.modules[f"{probe_package}.extra"]
    assert namespace == {}


def test_an_unknown_name_raises_attribute_error(probe_package: str) -> None:
    with pytest.raises(AttributeError, match="has no attribute 'missing'"):
        load_lazy_attribute(probe_package, "missing", {}, {})


def test_a_package_getattr_delegates_to_the_loader(
    tmp_path: Path, probe_package: str
) -> None:
    """The intended wiring: a PEP 562 ``__getattr__`` in the ``__init__``."""
    (tmp_path / probe_package / "__init__.py").write_text(
        "from tempest_common.lazy import load_lazy_attribute\n"
        f"_ATTRS = {{'ANSWER': '{probe_package}.values'}}\n"
        "def __getattr__(name: str) -> object:\n"
        "    return load_lazy_attribute(__name__, name, _ATTRS, globals())\n",
        encoding="utf-8",
    )
    package = importlib.import_module(probe_package)

    assert "ANSWER" not in vars(package)
    assert package.ANSWER == 42
    assert "ANSWER" in vars(package)
