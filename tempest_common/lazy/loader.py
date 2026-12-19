"""PEP 562 loader for package ``__init__`` files that re-export lazily.

A package that re-exports names from submodules with heavy or optional
dependencies pays for all of them on ``import package`` when the imports are
eager. A lazy ``__init__`` keeps a name map instead (exported name → defining
module) and delegates its module-level ``__getattr__`` to
:func:`load_lazy_attribute`, so a name loads its submodule on first access and
nothing else. ``tempest-fastapi-sdk`` uses it for ``genai``, ``agents``,
``chat``, ``schemas`` and ``utils``.

This module imports only the standard library on purpose: it runs before
any optional dependency is known to be installed.
"""

from __future__ import annotations

import importlib
import importlib.util
from collections.abc import Mapping, MutableMapping


def load_lazy_attribute(
    package: str,
    name: str,
    attributes: Mapping[str, str],
    namespace: MutableMapping[str, object],
) -> object:
    """Resolve ``name`` on ``package`` the way its eager imports used to.

    A name in ``attributes`` is imported from the submodule it maps to and
    cached in ``namespace``, so the hook runs once per name and later
    lookups are plain globals. A name outside the map that is a submodule
    is imported and returned, because the eager imports used to leave every
    submodule reachable as an attribute (``package.submodule`` after a bare
    ``import package``).

    Args:
        package (str): The lazy package's ``__name__``.
        name (str): The attribute being looked up.
        attributes (Mapping[str, str]): Exported name → module that defines
            it.
        namespace (MutableMapping[str, object]): The package's
            ``globals()``, where a resolved name is cached.

    Returns:
        object: The object the defining submodule exports under ``name``,
        or the submodule itself.

    Raises:
        AttributeError: When ``name`` is neither exported nor a submodule.
    """
    module_name = attributes.get(name)
    if module_name is None:
        submodule = f"{package}.{name}"
        if importlib.util.find_spec(submodule) is None:
            raise AttributeError(f"module {package!r} has no attribute {name!r}")
        return importlib.import_module(submodule)
    value: object = getattr(importlib.import_module(module_name), name)
    namespace[name] = value
    return value
