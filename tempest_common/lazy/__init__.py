"""PEP 562 lazy re-exports for package ``__init__`` files."""

from tempest_common.lazy.loader import load_lazy_attribute as load_lazy_attribute

__all__: list[str] = ["load_lazy_attribute"]
