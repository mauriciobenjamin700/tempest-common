"""Where :meth:`EmailUtils.render_template` looks for a template.

A project's own ``template_dir`` always comes first. After it come the
directories a **package** registered once per process with
:func:`register_bundled_templates`: ``tempest-fastapi-sdk`` ships the default
activation and password-reset e-mails that way, so a service that never set
``template_dir`` still renders them. With nothing registered, only
``template_dir`` is searched.

The registry is module state, one per process, like the one of
:mod:`tempest_common.errors.factories`. Register at import or startup: a
mailer memoizes its Jinja environment per locale on the first render, and a
directory registered after that render is not seen by it.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

_BUNDLED_TEMPLATES: dict[Path, str] = {}
"""Registered directory -> its default locale, in registration order."""


def register_bundled_templates(
    directory: str | Path, *, default_locale: str
) -> Callable[[], None]:
    """Add a package's default e-mail templates to every mailer's lookup.

    ``directory`` holds one subdirectory per locale
    (``<directory>/pt-BR/activation.html``) and, optionally, templates
    shared by every locale at its root. Registering the same directory again
    replaces its default locale.

    Args:
        directory (str | Path): The package's template root.
        default_locale (str): Locale subdirectory a render without
            ``locale`` reads.

    Returns:
        Callable[[], None]: Removes the registration; calling it twice is
        harmless. A package keeps the registration for the life of the
        process, a test undoes it.
    """
    root = Path(directory).resolve()
    _BUNDLED_TEMPLATES[root] = default_locale

    def unregister() -> None:
        """Forget the directory registered by this call."""
        _BUNDLED_TEMPLATES.pop(root, None)

    return unregister


def template_search_paths(template_dir: Path | None, locale: str | None) -> list[Path]:
    """List the directories a template is looked up in, first hit first.

    Args:
        template_dir (Path | None): The mailer's own directory.
        locale (str | None): The locale of the render; ``None`` skips the
            locale subdirectory of ``template_dir`` and reads each registered
            directory's default locale.

    Returns:
        list[Path]: ``template_dir/<locale>``, ``template_dir``, then for
        each registered directory its ``<locale>`` subdirectory and its root,
        both only when they exist. ``[]`` when there is nowhere to look.
    """
    paths: list[Path] = []
    if template_dir is not None:
        if locale is not None:
            paths.append(template_dir / locale)
        paths.append(template_dir)
    for root, default_locale in _BUNDLED_TEMPLATES.items():
        localized = root / (locale or default_locale)
        if localized.is_dir():
            paths.append(localized)
        if root.is_dir():
            paths.append(root)
    return paths


__all__: list[str] = ["register_bundled_templates", "template_search_paths"]
