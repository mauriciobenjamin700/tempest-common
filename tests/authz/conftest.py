"""Fixtures for :mod:`tempest_common.authz`."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tempest_common.authz.requires import _DENIAL_TYPES, _USER_TYPES
from tempest_common.errors import factories


@pytest.fixture(autouse=True)
def isolated_registries() -> Iterator[None]:
    """Leave every process-wide registry the tests touch as it was found.

    The error registries of :mod:`tempest_common.errors.factories` and the
    user and denial types of :mod:`tempest_common.authz.requires`. The two
    lists are imported by name because ``tempest_common.authz.requires`` as
    an attribute is the decorator, which shadows the submodule.
    """
    kinds = dict(factories._FACTORIES)
    classes = dict(factories._CLASS_FACTORIES)
    users = list(_USER_TYPES)
    denials = list(_DENIAL_TYPES)
    yield
    factories._FACTORIES.clear()
    factories._FACTORIES.update(kinds)
    factories._CLASS_FACTORIES.clear()
    factories._CLASS_FACTORIES.update(classes)
    _USER_TYPES[:] = users
    _DENIAL_TYPES[:] = denials
