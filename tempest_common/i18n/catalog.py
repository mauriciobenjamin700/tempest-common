"""Locale negotiation and the message catalog.

A :class:`MessageCatalog` maps ``(locale, key) -> template`` with locale
fallback (``pt`` answers for ``pt-BR`` and vice versa) and formats the
template with params, refusing to hand back literal braces when a param is
missing. :func:`parse_accept_language` and :meth:`MessageCatalog.negotiate`
pick a locale from a raw ``Accept-Language`` value -- a plain string, so the
caller reads it from whatever request object its framework has
(``request.headers`` in FastAPI, ``request.META["HTTP_ACCEPT_LANGUAGE"]`` in
Django).
"""

from __future__ import annotations

from collections.abc import Mapping
from string import Formatter
from typing import Any

DEFAULT_LOCALE: str = "pt-BR"
"""Locale used when ``Accept-Language`` is absent or matches nothing."""


def parse_accept_language(header: str | None) -> list[str]:
    """Parse an ``Accept-Language`` header into locales by descending ``q``.

    Args:
        header (str | None): The raw header value (e.g.
            ``"pt-BR,pt;q=0.9,en;q=0.8"``). ``None`` yields an empty list.

    Returns:
        list[str]: Locale tags ordered from most to least preferred,
        with the quality values stripped (e.g.
        ``["pt-BR", "pt", "en"]``).

    Notes:
        The header index is the sort tiebreaker, so tags sharing a quality
        value keep the order the client sent them in.
    """
    if not header:
        return []
    parsed: list[tuple[float, int, str]] = []
    for index, part in enumerate(header.split(",")):
        token = part.strip()
        if not token:
            continue
        tag, _, params = token.partition(";")
        tag = tag.strip()
        if not tag or tag == "*":
            continue
        quality = 1.0
        params = params.strip()
        if params.startswith("q="):
            try:
                quality = float(params[2:])
            except ValueError:
                quality = 1.0
        parsed.append((quality, index, tag))
    parsed.sort(key=lambda item: (-item[0], item[1]))
    return [tag for _, _, tag in parsed]


class MessageCatalog:
    """Maps ``(locale, key)`` to message templates with locale fallback.

    Locale keys are matched case-insensitively, first by the full tag
    (``"pt-br"``) and then by the primary subtag (``"pt"``), so a catalog
    holding ``"pt-BR"`` answers a request for ``"pt"`` and vice versa.
    """

    def __init__(self, translations: Mapping[str, Mapping[str, str]]) -> None:
        """Initialize the catalog.

        Args:
            translations (Mapping[str, Mapping[str, str]]): A mapping of
                locale tag to ``{message_key: template}``. Templates use
                :meth:`str.format` placeholders (e.g. ``"{email}"``).

        Notes:
            A primary-subtag index is built alongside the full-tag one, so a
            request for ``"en"`` matches a catalog holding ``"en-US"`` and
            vice versa. The first locale registered for a given primary
            subtag wins.
        """
        self._translations: dict[str, dict[str, str]] = {
            locale.strip().lower().replace("_", "-"): dict(table)
            for locale, table in translations.items()
        }
        self._by_primary: dict[str, dict[str, str]] = {}
        for locale, table in self._translations.items():
            self._by_primary.setdefault(locale.split("-", 1)[0], table)

    @property
    def locales(self) -> list[str]:
        """Return the locale tags this catalog knows, lower-cased.

        Returns:
            list[str]: The catalog's locale tags, lower-cased.
        """
        return list(self._translations)

    def _table_for(self, locale: str) -> dict[str, str]:
        """Return the best-matching translation table for ``locale``."""
        normalized = locale.strip().lower().replace("_", "-")
        table = self._translations.get(normalized)
        if table is not None:
            return table
        return self._by_primary.get(normalized.split("-", 1)[0], {})

    def supports(self, locale: str) -> bool:
        """Return whether this catalog can resolve keys for ``locale``.

        Matches full tags (``"pt-BR"``) and primary subtags (``"pt"``),
        case-insensitively and accepting ``_`` as a separator.

        Args:
            locale (str): The locale tag to check.

        Returns:
            bool: ``True`` when the catalog holds a translation table
            matching ``locale``.
        """
        normalized = locale.strip().lower().replace("_", "-")
        if not normalized:
            return False
        return (
            normalized in self._translations
            or normalized.split("-", 1)[0] in self._by_primary
        )

    def negotiate(
        self,
        accept_language: str | None,
        *,
        default_locale: str = DEFAULT_LOCALE,
    ) -> str:
        """Pick the best available locale for an ``Accept-Language`` header.

        Args:
            accept_language (str | None): The raw header value.
            default_locale (str): Returned when no preferred locale
                matches the catalog.

        Returns:
            str: A locale tag the catalog can resolve, or
            ``default_locale``.
        """
        for tag in parse_accept_language(accept_language):
            if self.supports(tag):
                return tag
        return default_locale

    def resolve(
        self,
        key: str,
        locale: str,
        params: Mapping[str, Any] | None = None,
    ) -> str | None:
        """Resolve a message key in a locale, formatting with params.

        Args:
            key (str): The message key (an exception ``code`` or an
                explicit ``message_key``).
            locale (str): The locale tag to resolve in.
            params (Mapping[str, Any] | None): Values interpolated into
                the template via :meth:`str.format`.

        Returns:
            str | None: The formatted message, or ``None`` when the key
            is unknown in the resolved locale **or** its template names a
            param that ``params`` does not carry.

            The second ``None`` is new in this version. The template used
            to come back unformatted, and the literal braces reached the
            end user: pydantic's ``email`` check reports ``value_error``
            with ``ctx={"reason": ...}``, so ``VALIDATION.value_error``
            (``"Valor inválido: {error}"``) answered
            ``"Valor inválido: {error}"`` on every malformed address.
            ``None`` hands the decision back to the caller, which already
            has a fallback for an unknown key. Use :meth:`template` to
            read the raw string.
        """
        template = self._table_for(locale).get(key)
        if template is None:
            return None
        fields = {
            name.split(".", 1)[0].split("[", 1)[0]
            for _, name, _, _ in Formatter().parse(template)
            if name is not None
        }
        if not fields:
            return template
        if not fields <= set(params or {}):
            return None
        try:
            return template.format(**(params or {}))
        except (KeyError, IndexError, AttributeError):
            return None

    def template(self, key: str, locale: str) -> str | None:
        """Return the raw template of a key, without formatting it.

        Args:
            key (str): The message key.
            locale (str): The locale tag to read from.

        Returns:
            str | None: The template as stored, placeholders included, or
            ``None`` when the key is unknown in the resolved locale.
        """
        return self._table_for(locale).get(key)

    def merge(self, other: Mapping[str, Mapping[str, str]]) -> MessageCatalog:
        """Return a new catalog with ``other`` overlaid on this one.

        Per-locale tables are merged key-by-key (``other`` wins), so a
        project can add new locales or override individual messages
        without restating the built-in catalog.

        Args:
            other (Mapping[str, Mapping[str, str]]): Additional
                translations to overlay.

        Returns:
            MessageCatalog: A new, independent catalog.
        """
        merged: dict[str, dict[str, str]] = {
            locale: dict(table) for locale, table in self._translations.items()
        }
        for locale, table in other.items():
            merged.setdefault(
                locale.strip().lower().replace("_", "-"),
                {},
            ).update(table)
        return MessageCatalog(merged)


__all__: list[str] = [
    "DEFAULT_LOCALE",
    "MessageCatalog",
    "parse_accept_language",
]
