"""The municipality dataset ships inside the wheel, next to the module.

:mod:`tempest_common.br.locations` reads ``br/data/br_locations.json`` through
:func:`importlib.resources.files`, so a wheel without it imports fine and fails
on the first ``list_states()`` call -- in the consumer's process, not here,
because the suite runs against the source tree. These tests build the real
wheel and look inside it.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import zipfile
from importlib import resources
from pathlib import Path

import pytest

ROOT: Path = Path(__file__).resolve().parents[2]
"""Repository root, where ``pyproject.toml`` lives."""

DATA_MEMBER: str = "tempest_common/br/data/br_locations.json"
"""Path of the dataset inside the wheel."""


@pytest.fixture(scope="module")
def built_wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the wheel from the working tree into a temporary directory.

    Args:
        tmp_path_factory (pytest.TempPathFactory): Pytest's factory for
            module-scoped temporary directories.

    Returns:
        Path: The single ``.whl`` file that ``uv build`` wrote.
    """
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    out = tmp_path_factory.mktemp("wheel")
    subprocess.run(
        [uv, "build", "--wheel", "--quiet", "--out-dir", str(out), str(ROOT)],
        check=True,
        capture_output=True,
        timeout=120,
    )
    wheels = sorted(out.glob("*.whl"))
    assert len(wheels) == 1, wheels
    return wheels[0]


def test_wheel_carries_the_dataset(built_wheel: Path) -> None:
    """The JSON is in the wheel, byte for byte the one in the source tree."""
    with zipfile.ZipFile(built_wheel) as wheel:
        assert DATA_MEMBER in wheel.namelist()
        shipped = wheel.read(DATA_MEMBER)

    assert shipped == (ROOT / DATA_MEMBER).read_bytes()


def test_dataset_lists_the_27_states(built_wheel: Path) -> None:
    """What ships parses into the 27 federative units the module expects."""
    with zipfile.ZipFile(built_wheel) as wheel:
        raw = json.loads(wheel.read(DATA_MEMBER))

    assert len(raw["dataLocals"]) == 27


def test_loader_resolves_the_package_resource() -> None:
    """The loader's resource path is the file that ships."""
    resource = resources.files("tempest_common.br") / "data" / "br_locations.json"

    assert resource.is_file()
