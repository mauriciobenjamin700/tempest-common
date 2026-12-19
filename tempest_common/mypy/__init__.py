"""mypy plugin: an enum field of a ``use_enum_values`` model reads as its value.

Enable it next to Pydantic's own plugin::

    [tool.mypy]
    plugins = ["pydantic.mypy", "tempest_common.mypy"]

This subpackage imports ``mypy`` itself, so it is meant to be loaded by mypy
only; nothing else in ``tempest_common`` imports it. The rules are described
in :mod:`tempest_common.mypy.enum_values`.
"""

from tempest_common.mypy.enum_values import METADATA_KEY as METADATA_KEY
from tempest_common.mypy.enum_values import EnumValuesPlugin as EnumValuesPlugin
from tempest_common.mypy.enum_values import plugin as plugin

__all__: list[str] = ["METADATA_KEY", "EnumValuesPlugin", "plugin"]
