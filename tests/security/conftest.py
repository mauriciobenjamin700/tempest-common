"""Fixtures for :mod:`tempest_common.security`: the error registry is isolated."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tempest_common.errors import factories


@pytest.fixture(autouse=True)
def isolated_registry() -> Iterator[None]:
    """Leave both process-wide registries as each test found them."""
    kinds = dict(factories._FACTORIES)
    classes = dict(factories._CLASS_FACTORIES)
    yield
    factories._FACTORIES.clear()
    factories._FACTORIES.update(kinds)
    factories._CLASS_FACTORIES.clear()
    factories._CLASS_FACTORIES.update(classes)
