"""The group B modules are inside the no-framework probe's walk."""

from tests.test_no_framework_import_guard import package_modules

GROUP_B_MODULES: tuple[str, ...] = (
    "tempest_common.logging",
    "tempest_common.logging.config",
    "tempest_common.logging.log",
    "tempest_common.redaction",
    "tempest_common.redaction.policy",
    "tempest_common.redaction.sentry",
)
"""Modules copied from tempest-fastapi-sdk's ``core``/``utils`` logging code."""


def test_logging_and_redaction_modules_are_probed() -> None:
    """``test_module_imports_without_frameworks`` runs over every one of them."""
    modules = set(package_modules())
    for module in GROUP_B_MODULES:
        assert module in modules
