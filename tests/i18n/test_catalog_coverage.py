"""Guard: every error category's ``code`` is translated in every locale.

The default locale is ``pt-BR``, so a code with no entry falls back to the
class's English ``message`` -- silently, and looking deliberate. The
``tempest-fastapi-sdk`` guard of the same name walks the SDK's exception
modules and keeps running there; this one walks
:mod:`tempest_common.errors`, the codes this package's catalog promises.

Blind spot: a specific subclass declared outside this package (the SDK's,
a project's) is the job of that package's own guard.
"""

from __future__ import annotations

import inspect

import pytest

import tempest_common.errors as errors_package
from tempest_common.errors import TempestError
from tempest_common.i18n import VALIDATION_KEY_PREFIX
from tempest_common.i18n.messages import _BUILTIN_TRANSLATIONS

LOCALES: tuple[str, ...] = ("pt-BR", "en-US")


def error_codes(namespace: object) -> set[str]:
    """Return the default ``code`` of every ``TempestError`` class exported.

    Args:
        namespace (object): A module whose public names are scanned.

    Returns:
        set[str]: The codes.
    """
    return {
        member.code
        for _, member in inspect.getmembers(namespace, inspect.isclass)
        if issubclass(member, TempestError)
    }


def code_keys(table: dict[str, str]) -> set[str]:
    """Return the error-code keys of one locale (no ``VALIDATION.``).

    Args:
        table (dict[str, str]): One locale's translations.

    Returns:
        set[str]: The keys.
    """
    return {key for key in table if not key.startswith(VALIDATION_KEY_PREFIX)}


@pytest.mark.parametrize("locale", LOCALES)
def test_every_category_code_is_translated(locale: str) -> None:
    missing = error_codes(errors_package) - set(_BUILTIN_TRANSLATIONS[locale])
    assert not missing, f"{locale} lacks {sorted(missing)}"


@pytest.mark.parametrize("locale", LOCALES)
def test_no_code_key_without_a_class(locale: str) -> None:
    orphans = code_keys(_BUILTIN_TRANSLATIONS[locale]) - error_codes(errors_package)
    assert not orphans, f"{locale} translates codes no class carries: {orphans}"


def test_the_guard_fires_on_a_new_category() -> None:
    class Namespace:
        class TeapotError(TempestError):
            code: str = "TEAPOT"

    assert "TEAPOT" not in set(_BUILTIN_TRANSLATIONS["pt-BR"])
    assert error_codes(Namespace) == {"TEAPOT"}
