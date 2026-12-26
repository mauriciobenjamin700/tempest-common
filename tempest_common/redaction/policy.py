"""Redaction of personal data and credentials from log records.

A service that handles personal data has to keep e-mails, tokens and
verification codes out of every log line — including the ones it did not
write itself: a traceback that quotes the payload, an ``extra=`` dict
someone passed whole, a third-party library logging an ``Authorization``
header. :class:`RedactionPolicy` describes what to hide and
:class:`RedactionFilter` applies it to a :class:`logging.LogRecord` before
any formatter sees it. :func:`tempest_common.logging.configure_logging` hangs
the filter on every handler it installs when called with ``redact=True``.
"""

import logging
import re
from collections.abc import (
    Collection,
    Hashable,
    Mapping,
    MutableMapping,
    MutableSequence,
    Sequence,
)
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, cast, overload

REDACTED: str = "[REDACTED]"
"""The default text that replaces every redacted value."""

DEFAULT_REDACT_KEYS: frozenset[str] = frozenset(
    {
        "api_key",
        "apikey",
        "authorization",
        "cookie",
        "credential",
        "email",
        "otp",
        "passwd",
        "password",
        "private_key",
        "secret",
        "signature",
        "token",
        "verification_code",
    }
)
"""Key fragments whose value is always redacted.

Matching is by **substring** on the key normalized to lower case with
``-`` turned into ``_``, so ``access_token``, ``X-API-Key``,
``Set-Cookie`` and ``client_secret`` all match. Substring matching errs on
the side of hiding: ``email_verified`` and ``token_type`` are redacted too,
which costs a field's readability and never leaks one.

Substring is right for an unambiguous name (``password``). A short, common
name such as ``code`` or ``pin`` would hide ``status_code`` and
``country_code`` as well, so it goes in :attr:`RedactionPolicy.exact_keys`,
compared by equality, instead.
"""

_EMAIL_LOCAL: str = r"[A-Za-z0-9._%+-]"
"""One character of the part of an e-mail address before the ``@``."""

_EMAIL_DOMAIN: str = r"@[A-Za-z0-9-]++(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}+"
"""The ``@`` of an e-mail address and what follows it."""

EMAIL_PATTERN: re.Pattern[str] = re.compile(
    rf"(?<!{_EMAIL_LOCAL}){_EMAIL_LOCAL}++{_EMAIL_DOMAIN}"
    rf"(?:{_EMAIL_LOCAL}*+{_EMAIL_DOMAIN})*+"
)
"""An e-mail address anywhere in a string.

It starts only where a run of address characters starts: trying every
character of a run costs the square of its length, and this pattern reads
every line that is logged. No repetition gives back what it took, so a
``fullmatch`` that fails does not retry either. Addresses glued together
(``a@b.co1@c.com``) are one match, because the second has no start of its
own.
"""

BEARER_PATTERN: re.Pattern[str] = re.compile(
    r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*",
    re.IGNORECASE,
)
"""A ``Bearer <credential>`` pair, the shape of an ``Authorization`` header."""

JWT_PATTERN: re.Pattern[str] = re.compile(
    r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*"
)
"""A compact JWS — three base64url segments, the header starting ``eyJ``.

The signature segment may be empty, which is what an ``alg: none`` token
looks like.
"""

SECRET_KEY_PATTERN: re.Pattern[str] = re.compile(
    r"\b(?:sk|rk)_(?:live_|test_)?[A-Za-z0-9]{8,}"
)
"""A third-party secret API key written ``sk_...`` / ``rk_...``.

Covers the RevenueCat secret key (``sk_`` and eight or more alphanumerics)
and the Stripe secret and restricted keys (``sk_live_``, ``sk_test_``,
``rk_live_``, ``rk_test_``). Not part of :data:`DEFAULT_REDACT_PATTERNS`;
:func:`~tempest_common.redaction.make_sentry_before_send` adds it to its default
policy, and a log policy opts in with ``extra_patterns``.
"""

CAPABILITY_PATH_SEGMENTS: tuple[str, ...] = (
    "activate",
    "email-change",
    "email-verify",
    "password-reset",
)
"""Path segments under which tempest-fastapi-sdk's routes take a token in the URL.

``make_auth_router`` mounts ``/activate/{token}``,
``/password-reset/{token}``, ``/email-change/{token}`` and
``/email-verify/{token}``, and ``make_auth_pages_router`` mounts
``/activate/{token}``. The segment after each is a live, single-use
credential: whoever reads it can redeem it.
"""

CAPABILITY_PATH_PATTERN: re.Pattern[str] = re.compile(
    "(?:"
    + "|".join(f"(?<=/{segment}/)" for segment in CAPABILITY_PATH_SEGMENTS)
    + r")(?!(?:request|confirm)(?:[/?#\s]|$))[^/?#\s\"']+"
)
"""The token segment of a :data:`CAPABILITY_PATH_SEGMENTS` URL.

Only the segment itself matches, so ``/auth/password-reset/<token>`` reads
``/auth/password-reset/[REDACTED]`` and the route stays visible. The literal
sibling routes (``/password-reset/request``, ``/email-change/confirm``) are
not tokens and are left alone.
"""

CAPABILITY_QUERY_PATTERN: re.Pattern[str] = re.compile(
    r"(?:^|(?<=[?&]))(?P<key>[\w.-]*(?:token|signature)=)[^&#]*",
    re.IGNORECASE,
)
"""A ``signature=`` or ``*token=`` parameter of a query string.

Covers the ``signature`` that ``sign_url`` (tempest-fastapi-sdk) appends
and the ``?token=`` the default activation and reset link templates carry.
"""

TEXT_CREDENTIAL_QUERY_KEYS: tuple[str, ...] = ("key", "ticket")
"""Query keys hidden inside free text by default, after a ``?`` or ``&``.

``ticket`` opens an SSE stream and ``key`` is how many APIs take their key in
the URL. ``code`` and ``state``, which
:func:`~tempest_common.redaction.redact_request_url` hides in a request URL,
are left to the application: a log line often quotes a URL whose ``code`` is
an error code.
"""


@lru_cache(maxsize=32)
def _compile_text_query_pattern(keys: tuple[str, ...]) -> re.Pattern[str]:
    """Compile the pattern of a query value quoted inside free text.

    Args:
        keys (tuple[str, ...]): The query keys, matched whole and ignoring
            case.

    Returns:
        re.Pattern[str]: The pattern; only the value is part of the match.
    """
    alternatives = "|".join(f"(?<=[?&]{re.escape(key)}=)" for key in keys)
    return re.compile(rf"(?:{alternatives})[^&#\s\"'<>]+", re.IGNORECASE)


def _registered_query_keys() -> set[str]:
    """Return the names given to ``register_credential_query_keys``.

    Imported on the call because ``url_redaction`` imports this module.

    Returns:
        set[str]: The process-wide registry itself.
    """
    from tempest_common.redaction import url_redaction

    return url_redaction._registered_keys


CREDENTIAL_QUERY_TEXT_PATTERN: re.Pattern[str] = _compile_text_query_pattern(
    TEXT_CREDENTIAL_QUERY_KEYS
)
"""The value of a :data:`TEXT_CREDENTIAL_QUERY_KEYS` parameter in free text.

It matches only as a query parameter, so ``GET /geocode?key=abc`` reads
``GET /geocode?key=[REDACTED]`` while ``cache miss, key=user:42``,
``ticket_id=42`` and ``monkey=1`` are left alone. A policy that has this
pattern also hides the names given to
:func:`~tempest_common.redaction.register_credential_query_keys`.
"""

DEFAULT_REDACT_PATTERNS: tuple[re.Pattern[str], ...] = (
    JWT_PATTERN,
    BEARER_PATTERN,
    EMAIL_PATTERN,
    CAPABILITY_PATH_PATTERN,
    CREDENTIAL_QUERY_TEXT_PATTERN,
)
"""The patterns redacted from free text by default, in application order."""

_MAX_DEPTH: int = 8
"""How deep :meth:`RedactionPolicy.redact_value` walks nested containers.

Below this depth the remaining value is rendered with ``str`` and passed
through the text patterns, so a self-referencing structure terminates and
nothing past the limit escapes the patterns.
"""

_RECORD_FIELDS: frozenset[str] = frozenset(
    vars(logging.LogRecord("", 0, "", 0, "", None, None))
) | {"message", "asctime", "taskName"}
"""Attribute names every ``LogRecord`` carries, i.e. not ``extra=`` keys."""

type RedactedValue = (
    bool
    | int
    | float
    | str
    | list[RedactedValue]
    | dict[Hashable, RedactedValue]
    | None
)
"""What :meth:`RedactionPolicy.redact_value` returns, at any depth.

A scalar that cannot carry text, a redacted string (every other object is
rendered with ``str`` first), a list (from any list, tuple or set) or a
dict whose keys are the input's keys, unchanged.
"""

_EXCEPTION_FORMATTER: logging.Formatter = logging.Formatter()
"""Renders ``exc_info`` the way the stdlib formatter would."""

_PAIR_NAME_PATTERN: re.Pattern[str] = re.compile(r"[A-Za-z0-9_.-]{1,128}")
"""What the first item of a ``(name, value)`` pair must look like.

A header or field name: no spaces, no punctuation beyond ``_``, ``.`` and
``-``. A two-item list of sentences that merely quotes ``token`` is not a
pair.
"""

_RENDERED_BYTES_PATTERN: re.Pattern[str] = re.compile(
    r"b(?P<quote>['\"])(?P<inner>.*)(?P=quote)", re.DOTALL
)
"""A ``bytes`` object as ``repr`` writes it, ``b'...'``.

``sentry-sdk`` serializes the ASGI scope's ``bytes`` header names and
values this way, so ``(b"cookie", b"...")`` reaches ``before_send`` as
``["b'cookie'", "b'...'"]``.
"""


def _pair_name(item: object) -> str | None:
    """Return the name a pair's first item spells, when it is name-shaped.

    Args:
        item (object): The first item of a two-item list or tuple.

    Returns:
        str | None: The name -- decoded from ``bytes``, or unwrapped from
        its ``b'...'`` rendering -- or ``None`` when ``item`` is not text
        or does not look like a header or field name.
    """
    if isinstance(item, bytes | bytearray):
        text = bytes(item).decode("latin-1")
    elif isinstance(item, str):
        rendered = _RENDERED_BYTES_PATTERN.fullmatch(item)
        text = rendered["inner"] if rendered is not None else item
    else:
        return None
    return text if _PAIR_NAME_PATTERN.fullmatch(text) is not None else None


def redact_capability_url(value: str, *, replacement: str = REDACTED) -> str:
    """Hide the credentials tempest-fastapi-sdk puts in URLs.

    Replaces the token segment of every :data:`CAPABILITY_PATH_SEGMENTS`
    route and the value of every ``signature=`` / ``*token=`` query
    parameter. Apply it separately to a path and to a query string, which
    is what ``AccessLogMiddleware`` in tempest-fastapi-sdk does by
    default.

    Args:
        value (str): A request path, or a raw query string (no leading
            ``?`` needed).
        replacement (str): What a hidden value is written as.

    Returns:
        str: ``value`` with those credentials replaced.

    Examples:
        >>> redact_capability_url("/auth/password-reset/abc123")
        '/auth/password-reset/[REDACTED]'
        >>> redact_capability_url("expires=60&signature=deadbeef")
        'expires=60&signature=[REDACTED]'
    """
    value = CAPABILITY_PATH_PATTERN.sub(lambda _match: replacement, value)
    return CAPABILITY_QUERY_PATTERN.sub(lambda match: match["key"] + replacement, value)


def _build_key_value_pattern(replacement: str) -> re.Pattern[str]:
    """Compile the ``key=value`` / ``key: value`` pattern for a replacement.

    The value runs to the real delimiter — whitespace, ``"``, ``'``, ``,``,
    ``;``, ``&`` or the end of the text. A closing ``]`` or ``}`` does not
    end it when more value follows, so ``password=ab]cdef`` is redacted whole
    instead of leaking ``cdef`` (#989). A bracketed group inside the value
    (``[abc]``) is one unit, so ``token=[REDACTED]`` written by another
    marker (``[Filtered]``) is consumed with its own bracket. Only closing
    characters that end the value **and** have no opening partner in it stay
    outside, which is what keeps ``[token=abc]`` reading
    ``[token=[REDACTED]]``; the cost is that a secret ending in an unpaired
    ``]`` or ``}`` keeps that last character in clear.

    The replacement itself is accepted as one unit too, ahead of the rest,
    so an already-redacted value matches whole and the policy can leave it
    alone — idempotence for any marker, bracketed or not. The pattern
    depends on :attr:`RedactionPolicy.replacement`, so it is compiled per
    policy rather than once at import.

    Args:
        replacement (str): The marker a redacted value is written as.

    Returns:
        re.Pattern[str]: The compiled ``key=value`` / ``key: value`` pattern.
    """
    marker = f"{re.escape(replacement)}|" if replacement else ""
    bare = r"[^\s\"',;&}\]]"
    group = r"\[[^\s\"',;&}\[\]]*\]"
    closers = rf"[\]}}]+(?={bare})"
    return re.compile(
        r"(?<![\w-])(?P<key>[\w-]++)"
        r"(?P<sep>[\"']?\s*[=:]\s*[\"']?)"
        r"(?P<value>(?:(?:basic|bearer|digest|token)\s+)?"
        rf"(?:{marker}{group}|{bare}|{closers})++)",
        re.IGNORECASE,
    )


def _normalize_key(key: str) -> str:
    """Normalize a key for sensitive-fragment matching.

    Args:
        key (str): The raw key (``extra=`` name, dict key, header name).

    Returns:
        str: The key in lower case with ``-`` replaced by ``_``.
    """
    return key.lower().replace("-", "_")


_KEY_CACHE_LIMIT: int = 4096
"""How many distinct keys :meth:`RedactionPolicy.is_sensitive_key` remembers.

``extra=`` names repeat on every record and come from code, so a small
cache answers almost every lookup; the limit bounds memory when keys come
from data (the keys of a payload dict logged whole).
"""


@dataclass(frozen=True, slots=True)
class RedactionPolicy:
    """What :class:`RedactionFilter` hides from a log record.

    Two mechanisms run together:

    * **Sensitive keys** — any mapping key (an ``extra=`` field, a key of a
      dict passed as a log argument or nested in one) whose normalized name
      contains one of :attr:`keys` / :attr:`extra_keys` has its whole value
      replaced. The same keys also drive a ``key=value`` / ``key: value``
      pattern over free text, so ``?token=abc`` in a query string and
      ``{'password': 'x'}`` quoted in an exception message are caught.
    * **Text patterns** — every string (message, traceback, stack, string
      values) has each of :attr:`patterns` / :attr:`extra_patterns`
      replaced. The defaults cover e-mail addresses, ``Bearer`` credentials
      and JWTs, plus the token segment of tempest-fastapi-sdk's capability routes
      (:data:`CAPABILITY_PATH_PATTERN`) and the ``?ticket=`` and ``?key=`` of
      a URL (:data:`CREDENTIAL_QUERY_TEXT_PATTERN`).

    Use :attr:`extra_keys` / :attr:`extra_patterns` to add domain terms
    without restating the defaults; set :attr:`keys` / :attr:`patterns`
    only to replace them.

    Attributes:
        keys (Collection[str]): Base sensitive key fragments. Defaults to
            :data:`DEFAULT_REDACT_KEYS`.
        extra_keys (Collection[str]): Additional key fragments, added to
            :attr:`keys`.
        exact_keys (Collection[str]): Keys matched by **equality** after the
            same normalization, for a short name a substring would
            over-match: ``exact_keys={"code"}`` hides ``code`` and ``Code``
            but leaves ``status_code`` alone. They apply everywhere the
            fragments do — ``extra=`` fields, nested dicts and ``key=value``
            in free text.
        patterns (Sequence[re.Pattern[str] | str]): Base text patterns.
            Defaults to :data:`DEFAULT_REDACT_PATTERNS`. Strings are
            compiled.
        extra_patterns (Sequence[re.Pattern[str] | str]): Additional text
            patterns, applied after :attr:`patterns`.
        replacement (str): The text written in place of each redacted
            value. Defaults to :data:`REDACTED`.
    """

    keys: Collection[str] = DEFAULT_REDACT_KEYS
    extra_keys: Collection[str] = ()
    exact_keys: Collection[str] = ()
    patterns: Sequence[re.Pattern[str] | str] = DEFAULT_REDACT_PATTERNS
    extra_patterns: Sequence[re.Pattern[str] | str] = ()
    replacement: str = REDACTED
    _fragments: tuple[str, ...] = field(init=False, repr=False, compare=False)
    _exact: frozenset[str] = field(init=False, repr=False, compare=False)
    _compiled: tuple[re.Pattern[str], ...] = field(
        init=False, repr=False, compare=False
    )
    _key_value: re.Pattern[str] = field(init=False, repr=False, compare=False)
    _key_cache: dict[str, bool] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Normalize the key fragments and compile every pattern once.

        Compiling here keeps the per-record cost to matching only; the
        filter runs on every record a handler admits.
        """
        fragments = tuple(
            sorted({_normalize_key(key) for key in (*self.keys, *self.extra_keys)})
        )
        compiled = tuple(
            pattern if isinstance(pattern, re.Pattern) else re.compile(pattern)
            for pattern in (*self.patterns, *self.extra_patterns)
        )
        object.__setattr__(self, "_fragments", fragments)
        object.__setattr__(
            self, "_exact", frozenset(_normalize_key(key) for key in self.exact_keys)
        )
        object.__setattr__(self, "_compiled", compiled)
        object.__setattr__(
            self, "_key_value", _build_key_value_pattern(self.replacement)
        )
        object.__setattr__(self, "_key_cache", {})

    def is_sensitive_key(self, key: str) -> bool:
        """Return whether a key's value must be redacted whole.

        Args:
            key (str): The key to test, normalized to lower case with ``-``
                turned into ``_``. It matches when it equals one of
                :attr:`exact_keys` or contains one of the fragments.

        Returns:
            bool: ``True`` when the key is sensitive.
        """
        cached = self._key_cache.get(key)
        if cached is not None:
            return cached
        normalized = _normalize_key(key)
        sensitive = normalized in self._exact or any(
            fragment in normalized for fragment in self._fragments
        )
        if len(self._key_cache) < _KEY_CACHE_LIMIT:
            self._key_cache[key] = sensitive
        return sensitive

    def _replace_pair(self, match: re.Match[str]) -> str:
        """Redact the value of a ``key=value`` match when the key is sensitive.

        The match is left intact only when the whole value **is** the
        replacement — that is what makes redaction idempotent when the
        message renders an already redacted argument. Any other value is a
        real secret and is redacted whole: a bare ``startswith`` would leave
        ``password=***hunter2`` in clear when ``replacement="***"``, and the
        value group itself already keeps a marker that merely starts a
        longer value (``token=[REDACTED]supersecret``) as one value.

        Args:
            match (re.Match[str]): A match of the policy's ``key=value``
                pattern.

        Returns:
            str: The pair with its value replaced, or the match unchanged
            when the key is not sensitive — or the whole value already is
            the replacement.
        """
        if self.is_sensitive_key(match["key"]):
            if match["value"] == self.replacement:
                return match[0]
            return match["key"] + match["sep"] + self.replacement
        return match[0]

    def _replace_match(self, match: re.Match[str]) -> str:
        """Return :attr:`replacement` verbatim for a pattern match.

        Passed to ``re.sub`` as a function rather than handing it the
        replacement string: a string is read as a substitution template, so
        a backslash in it raised ``re.error`` (``\\o``), expanded into a
        different marker (``\\n``) or echoed the secret back (``\\g<0>``),
        and the marker no longer matched the one ``key=value`` pairs get
        (#963).

        Args:
            match (re.Match[str]): A match of one of the policy's patterns.

        Returns:
            str: :attr:`replacement`, unchanged.
        """
        del match
        return self.replacement

    def _is_sensitive_pair(self, name: object, value: object) -> bool:
        """Tell whether ``(name, value)`` is a sensitive name next to text.

        Args:
            name (object): The pair's first item.
            value (object): The pair's second item.

        Returns:
            bool: ``True`` when ``name`` is name-shaped and sensitive under
            :meth:`is_sensitive_key`, and ``value`` is ``str``, ``bytes``
            or ``bytearray``. A container value is walked, never replaced.
        """
        if not isinstance(value, str | bytes | bytearray):
            return False
        header = _pair_name(name)
        return header is not None and self.is_sensitive_key(header)

    def _masked_pair(self, name: object, value: object) -> object | None:
        """Return the masked value of a sensitive ``(name, value)`` pair.

        The ASGI ``scope`` carries headers as ``(name, value)`` tuples, and
        ``sentry-sdk`` renders them as ``["b'cookie'", "b'...'"]``. The
        name is a sibling item, not a mapping key, and the value of a
        ``Cookie`` or ``X-Token`` header has no shape a text pattern
        recognises, so without this the session cookie and the shared
        token reach the event in clear.

        Args:
            name (object): The pair's first item.
            value (object): The pair's second item.

        Returns:
            object | None: The replacement for ``value`` -- of the same
            type, and in its ``b'...'`` rendering when it was rendered --
            or ``None`` when the pair is not a sensitive name next to a
            text value. A ``bytearray`` is rewritten in place and returned.
        """
        if not self._is_sensitive_pair(name, value):
            return None
        if isinstance(value, str):
            rendered = _RENDERED_BYTES_PATTERN.fullmatch(value)
            if rendered is None:
                return self.replacement
            quote = rendered["quote"]
            return f"b{quote}{self.replacement}{quote}"
        if isinstance(value, bytes):
            return self.replacement.encode("utf-8")
        if isinstance(value, bytearray):
            value[:] = self.replacement.encode("utf-8")
            return value
        return None

    def redact_text(self, text: str) -> str:
        """Redact sensitive ``key=value`` pairs and pattern matches.

        Args:
            text (str): Any free text — a message, a traceback, a stack.

        Returns:
            str: The text with every match replaced by
            :attr:`replacement`. The key and separator of a ``key=value``
            pair are kept, so the line still says *what* was hidden.
        """
        if (self._fragments or self._exact) and ("=" in text or ":" in text):
            text = self._key_value.sub(self._replace_pair, text)
        for pattern in self._compiled:
            text = pattern.sub(self._replace_match, text)
        if (
            "=" in text
            and CREDENTIAL_QUERY_TEXT_PATTERN in self._compiled
            and (registered := _registered_query_keys())
        ):
            pattern = _compile_text_query_pattern(tuple(sorted(registered)))
            text = pattern.sub(self._replace_match, text)
        return text

    @overload
    def redact_value[K: Hashable](
        self, value: Mapping[K, object]
    ) -> dict[K, RedactedValue]: ...

    @overload
    def redact_value[T](
        self,
        value: list[T] | set[T] | tuple[object, ...] | frozenset[object],
    ) -> list[RedactedValue]: ...

    @overload
    def redact_value(self, value: object) -> RedactedValue: ...

    def redact_value(self, value: object) -> object:
        """Redact a value of any shape, recursing into containers.

        Mappings have sensitive keys replaced and the remaining values
        redacted; lists, tuples and sets are redacted item by item (and
        come back as lists), and a two-item list or tuple whose first item
        is a sensitive name (``(b"cookie", b"...")``, ``["X-Token",
        "..."]``) has its text value replaced whole; strings go through
        :meth:`redact_text`; ``bool``/``int``/``float``/``None`` are kept.
        Anything else is rendered with ``str`` first — which is what
        :class:`~tempest_common.logging.JSONFormatter` would write for it
        anyway — so an object whose ``repr`` quotes an e-mail does not slip
        past.

        Args:
            value (object): The value to redact.

        Returns:
            RedactedValue: A redacted copy — a ``dict`` with the same keys
            for a mapping, a ``list`` for any other container. The input
            is never mutated.
        """
        return self._redact(value, 0)

    def _redact(self, value: Any, depth: int) -> RedactedValue:
        """Redact ``value`` at a given nesting depth.

        Args:
            value (Any): The value to redact.
            depth (int): How many containers deep ``value`` sits; past
                :data:`_MAX_DEPTH` the value is redacted as text.

        Returns:
            RedactedValue: A redacted copy of ``value``.
        """
        if value is None or isinstance(value, bool | int | float):
            return value
        if isinstance(value, str):
            return self.redact_text(value)
        if depth >= _MAX_DEPTH:
            return self.redact_text(str(value))
        if isinstance(value, Mapping):
            return {
                key: (
                    self.replacement
                    if self.is_sensitive_key(str(key))
                    else self._redact(item, depth + 1)
                )
                for key, item in value.items()
            }
        if isinstance(value, list | tuple | set | frozenset):
            items = [self._redact(item, depth + 1) for item in value]
            if (
                isinstance(value, list | tuple)
                and len(value) == 2
                and self._is_sensitive_pair(value[0], value[1])
            ):
                items[1] = self.replacement
            return items
        return self.redact_text(str(value))

    def redact_in_place[T](self, value: T) -> T:
        """Redact a structure where it stands, keeping every node's type.

        The counterpart of :meth:`redact_value` for a payload that must
        keep its shape — a Sentry event, a JSON document about to be sent.
        Differences:

        * **No depth limit.** Dicts, lists and sets are walked with an
          explicit stack, so a node fifty levels down is still a dict, never
          the ``str`` of one. A container met twice (a cycle, or one object
          shared by two parents) is walked once.
        * **In place.** A mutable mapping has sensitive keys' values
          replaced and the others redacted; a list (or any mutable
          sequence) has its items replaced by index; a ``set`` is refilled;
          a ``bytearray`` is rewritten. Each comes back as the same object.
        * **Types kept.** A ``str`` goes through :meth:`redact_text`;
          ``bytes`` is decoded as UTF-8 with ``surrogateescape`` (so any
          byte sequence round-trips), redacted and encoded back; a
          ``tuple`` (a named tuple too) and a ``frozenset`` are rebuilt as
          the same type around their redacted items.
        * **Other objects are left alone** — numbers, ``None``, a read-only
          mapping, an arbitrary object. Nothing is rendered with ``str``,
          so nothing changes type; a secret held only inside such an object
          is not reached.

        Keys are never rewritten, only tested with :meth:`is_sensitive_key`
        (``str(key)`` for a non-string key, so ``b"authorization"`` is
        sensitive too).

        A two-item list or tuple is also read as a ``(name, value)`` pair:
        when its first item is a header- or field-shaped name (``str``,
        ``bytes``, or the ``b'...'`` rendering ``sentry-sdk`` writes for
        ``bytes``) that :meth:`is_sensitive_key` accepts, and its second is
        text, the second is replaced whole, keeping its type. That is what
        hides the ``Cookie`` and ``X-Token`` headers of an ASGI ``scope``,
        whose values have no recognisable shape.

        Args:
            value (T): The structure to redact.

        Returns:
            T: ``value`` itself for a mutable container, the redacted copy
            for a ``str``, ``bytes``, ``tuple`` or ``frozenset``, and
            ``value`` unchanged for anything else.

        Examples:
            >>> event = {"vars": {"headers": [(b"authorization", b"Bearer abc")]}}
            >>> RedactionPolicy().redact_in_place(event) is event
            True
            >>> event["vars"]["headers"]
            [(b'authorization', b'[REDACTED]')]
        """
        seen: set[int] = set()
        pending: list[object] = []
        result = self._redact_node(value, seen, pending)
        while pending:
            container = pending.pop()
            if isinstance(container, MutableMapping):
                for key, item in list(container.items()):
                    container[key] = (
                        self.replacement
                        if self.is_sensitive_key(str(key))
                        else self._redact_node(item, seen, pending)
                    )
            elif isinstance(container, MutableSequence):
                for index, item in enumerate(container):
                    container[index] = self._redact_node(item, seen, pending)
                if len(container) == 2:
                    masked = self._masked_pair(container[0], container[1])
                    if masked is not None:
                        container[1] = masked
            elif isinstance(container, set):
                items = [self._redact_node(item, seen, pending) for item in container]
                container.clear()
                container.update(items)
        return result

    def _redact_node[T](self, value: T, seen: set[int], pending: list[object]) -> T:
        """Redact one node for :meth:`redact_in_place`.

        A mutable container is not walked here: it is queued on
        ``pending`` (once, tracked by ``id`` in ``seen``) and returned as
        is, which is what keeps the walk free of recursion through dicts and
        lists. Only immutable containers — tuples and frozensets, whose new
        items must exist before the container does — recurse.

        Args:
            value (T): The node to redact.
            seen (set[int]): ``id`` of every mutable container already
                queued.
            pending (list[object]): The mutable containers still to walk.

        Returns:
            T: The redacted node, of the same type as ``value``.
        """
        node: object = value
        redacted: object
        if node is None or isinstance(node, bool | int | float):
            return value
        if isinstance(node, str):
            redacted = self.redact_text(node)
        elif isinstance(node, bytes):
            text = node.decode("utf-8", "surrogateescape")
            cleaned = self.redact_text(text)
            redacted = (
                node if cleaned == text else cleaned.encode("utf-8", "surrogateescape")
            )
        elif isinstance(node, bytearray):
            text = node.decode("utf-8", "surrogateescape")
            cleaned = self.redact_text(text)
            if cleaned != text:
                node[:] = cleaned.encode("utf-8", "surrogateescape")
            redacted = node
        elif isinstance(node, MutableMapping | MutableSequence | set):
            if id(node) not in seen:
                seen.add(id(node))
                pending.append(node)
            redacted = node
        elif isinstance(node, tuple):
            items = [self._redact_node(item, seen, pending) for item in node]
            if len(items) == 2:
                masked = self._masked_pair(items[0], items[1])
                if masked is not None:
                    items[1] = masked
            make = getattr(type(node), "_make", None)
            redacted = make(items) if callable(make) else tuple(items)
        elif isinstance(node, frozenset):
            redacted = frozenset(
                self._redact_node(item, seen, pending) for item in node
            )
        else:
            redacted = node
        return cast("T", redacted)


class RedactionFilter(logging.Filter):
    """Redact a log record in place before any formatter renders it.

    Attach it to a **handler**, not a logger: a logger's filters do not run
    for records propagated from its children, a handler's do.
    :func:`tempest_common.logging.configure_logging` does that for every
    handler it installs when ``redact`` is set; attach it yourself to any
    handler you add on top (Sentry, a syslog sink).

    What it rewrites:

    * ``msg`` / ``args`` — the message is rendered, redacted, and stored
      back as ``msg`` with ``args`` cleared, so the original arguments do
      not reach the formatter. A mapping argument has its sensitive keys
      replaced before rendering.
    * ``exc_text`` — the traceback is rendered from ``exc_info`` (unless a
      previous step already did) and redacted. Both the stdlib formatter
      and :class:`~tempest_common.logging.JSONFormatter` prefer ``exc_text``
      over re-rendering ``exc_info``.
    * ``stack_info`` — redacted as text.
    * every ``extra=`` field — sensitive keys replaced whole, other values
      through :meth:`RedactionPolicy.redact_value`.

    The record is marked once redacted by a given policy, so the several
    handlers :func:`~tempest_common.logging.configure_logging` installs pay for
    it once per record. The filter never drops a record.

    Attributes:
        policy (RedactionPolicy): What to redact.
    """

    _MARKER: str = "_tempest_redaction_policy"

    def __init__(self, policy: RedactionPolicy | None = None) -> None:
        """Initialize the filter.

        Args:
            policy (RedactionPolicy | None): What to redact. ``None`` uses
                ``RedactionPolicy()`` — the default keys and patterns.
        """
        super().__init__()
        self.policy: RedactionPolicy = policy or RedactionPolicy()

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact ``record`` in place.

        A message whose arguments do not match its format string is not
        rendered here (that error belongs to the handler, which reports it
        through ``handleError``); its template and arguments are redacted
        separately instead, so the error report does not leak them either.

        Args:
            record (logging.LogRecord): The record to redact.

        Returns:
            bool: Always ``True`` — redaction never suppresses a record.
        """
        policy = self.policy
        if record.__dict__.get(self._MARKER) is policy:
            return True

        args: Any = record.args
        if isinstance(args, Mapping):
            record.args = policy.redact_value(args)
        try:
            message = record.getMessage()
        except Exception:
            record.msg = policy.redact_text(str(record.msg))
            if record.args:
                redacted_args = policy.redact_value(record.args)
                record.args = (
                    redacted_args
                    if isinstance(redacted_args, dict)
                    else tuple(redacted_args)
                )
        else:
            record.msg = policy.redact_text(message)
            record.args = None

        if record.exc_info and not record.exc_text:
            record.exc_text = _EXCEPTION_FORMATTER.formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = policy.redact_text(record.exc_text)
        if record.stack_info:
            record.stack_info = policy.redact_text(record.stack_info)

        for key, value in list(record.__dict__.items()):
            if key in _RECORD_FIELDS or key.startswith("_"):
                continue
            record.__dict__[key] = (
                policy.replacement
                if policy.is_sensitive_key(key)
                else policy.redact_value(value)
            )

        record.__dict__[self._MARKER] = policy
        return True


__all__: list[str] = [
    "BEARER_PATTERN",
    "CAPABILITY_PATH_PATTERN",
    "CAPABILITY_PATH_SEGMENTS",
    "CAPABILITY_QUERY_PATTERN",
    "CREDENTIAL_QUERY_TEXT_PATTERN",
    "DEFAULT_REDACT_KEYS",
    "DEFAULT_REDACT_PATTERNS",
    "EMAIL_PATTERN",
    "JWT_PATTERN",
    "REDACTED",
    "SECRET_KEY_PATTERN",
    "TEXT_CREDENTIAL_QUERY_KEYS",
    "RedactedValue",
    "RedactionFilter",
    "RedactionPolicy",
    "redact_capability_url",
]
