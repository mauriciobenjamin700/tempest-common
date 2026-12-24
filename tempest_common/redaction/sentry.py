"""A Sentry ``before_send`` that redacts credentials by value.

Sentry's ``EventScrubber`` hides a value by the **name of its key**. A
credential that has no key of its own passes through: with stack-frame
variables on, the ASGI ``scope`` shows up in the frame's ``vars`` with its
headers as a list of pairs, rendered ``["b'authorization'", "b'Bearer
eyJ...'"]``, and the token reaches Sentry in clear text. The
``Authorization`` value is caught by its ``Bearer`` shape; the ``Cookie``
and ``X-Token`` values have no shape, so the policy reads every two-item
list whose first item is a sensitive name as a ``(name, value)`` pair.
:func:`make_sentry_before_send` builds a ``before_send`` that runs a
:class:`~tempest_common.redaction.RedactionPolicy` over every string of the
event, at any depth, in place, so the event keeps its shape.

The value a validation refused has no key and no shape either: ``str`` of a
pydantic error prints ``input_value='...'``, and Sentry sends that text once
per exception of the chain and again in the frames' ``vars``. The callback
reads the exception off Sentry's hint and writes
:func:`~tempest_common.redaction.describe_exception`'s summary in its place.

Nothing here imports ``sentry_sdk``: the callback only needs the event's
shape, a mapping.
"""

import re
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
from typing import Final, Protocol

from tempest_common.redaction.exceptions import _hide, _quoted_texts
from tempest_common.redaction.policy import SECRET_KEY_PATTERN, RedactionPolicy

SENTRY_FILTERED: Final[str] = "[Filtered]"
"""The marker the default Sentry policy writes in place of a secret.

It is the text Sentry's own ``EventScrubber`` writes, so a value hidden by
key name and one hidden by value read the same in the Sentry UI.
"""

SENTRY_META_KEY: Final[str] = "_meta"
"""The top-level event key :func:`make_sentry_before_send` leaves alone.

``sentry-sdk`` 2.x puts its annotations there, keyed by the path of the
annotated value: a truncated frame variable named ``token`` yields
``_meta.exception.values.0.stacktrace.frames.1.vars.token`` holding
``{"": {"rem": [...]}}``. It carries no event data, and redacting it by key
would turn that annotation into a string.
"""


_SENTRY_EXTRA_KEYS: Final[tuple[str, ...]] = ("session",)
"""Key fragments the default Sentry policy adds to the default keys.

The session cookie (``tempest_session`` by default in tempest-fastapi-sdk)
carries an opaque id with no recognisable shape, so ``tempest_session=...``
quoted in an exception message or a frame variable named ``session_id``
would otherwise reach Sentry in clear.
"""


_INPUT_VALUE: Final[re.Pattern[str]] = re.compile(r"(?<=\binput_value=)[^\n]+")
"""The refused value in the text of a pydantic error, to the end of its line.

For a text that reaches Sentry without the exception, such as
``logger.error(f"refused: {error}")``. The rest of the line is the input's
type, and a value may contain anything that would mark an earlier end.
"""

_CUT_MARK: Final[str] = "..."
"""What ``sentry-sdk`` writes at the end of a text it cut."""

_MIN_CUT: Final[int] = 8
"""Fewest characters of a cut text that identify it.

Fewer would match the end of an unrelated text by chance.
"""


@dataclass(frozen=True, slots=True)
class _RefusedValues(RedactionPolicy):
    """Hides what a failed validation quoted, and nothing else.

    A policy only to reuse :meth:`RedactionPolicy.redact_in_place`, which
    walks the event.

    Attributes:
        quoted (Mapping[str, str]): Raw exception text to its safe summary.
    """

    quoted: Mapping[str, str] = field(default_factory=dict)

    def is_sensitive_key(self, key: str) -> bool:
        """Leave every key alone.

        Args:
            key (str): The key.

        Returns:
            bool: ``False``.
        """
        return False

    def redact_text(self, text: str) -> str:
        """Hide the quoted texts, whole or cut, and any ``input_value``.

        Args:
            text (str): A string of the event.

        Returns:
            str: The text, safe to send.
        """
        hidden = self._hide_cut(_hide(text, self.quoted))
        return _INPUT_VALUE.sub(lambda _match: self.replacement, hidden)

    def _hide_cut(self, text: str) -> str:
        """Hide a quoted text of which Sentry kept only the beginning.

        Args:
            text (str): A string of the event.

        Returns:
            str: The text with its cut end replaced by the summary.
        """
        if not self.quoted or not text.endswith(_CUT_MARK):
            return text
        kept = text.removesuffix(_CUT_MARK)
        for raw, summary in self.quoted.items():
            start = kept.find(raw[:_MIN_CUT], max(0, len(kept) - len(raw)))
            while 0 <= start <= len(kept) - _MIN_CUT:
                if raw.startswith(kept[start:]):
                    return kept[:start] + summary
                start = kept.find(raw[:_MIN_CUT], start + 1)
        return text


def _exception_of(hint: object) -> BaseException | None:
    """Return the exception Sentry is about to report.

    Args:
        hint (object): Sentry's hint dict.

    Returns:
        BaseException | None: The exception, or ``None`` when the event did
        not come from one.
    """
    exc_info = hint.get("exc_info") if isinstance(hint, Mapping) else None
    error = exc_info[1] if isinstance(exc_info, tuple) and len(exc_info) == 3 else None
    return error if isinstance(error, BaseException) else None


class SentryBeforeSend(Protocol):
    """What :func:`make_sentry_before_send` returns.

    Generic in the event type, so it is accepted wherever ``sentry_sdk``
    expects ``Callable[[Event, Hint], Event | None]``: the event comes back
    as the same object and the same type, never ``None`` — redaction does
    not drop events.
    """

    def __call__[E: Mapping[str, object]](self, event: E, hint: object, /) -> E:
        """Redact ``event`` in place and return it.

        Args:
            event (E): The event ``sentry_sdk`` is about to send.
            hint (object): Sentry's hint dict, read for its ``exc_info``.

        Returns:
            E: ``event`` itself, redacted.
        """
        ...


def make_sentry_before_send(policy: RedactionPolicy | None = None) -> SentryBeforeSend:
    """Build a Sentry ``before_send`` that redacts credentials by value.

    Every string of the event — exception messages, breadcrumb messages,
    frame ``vars`` at any depth, request data — goes through ``policy``'s
    text patterns and ``key=value`` rule, and every mapping key ``policy``
    deems sensitive has its value replaced, all through
    :meth:`RedactionPolicy.redact_in_place`: no depth limit, the event
    mutated where it stands, tuples and ``bytes`` kept as such. The top-level
    :data:`SENTRY_META_KEY` annotations are skipped.

    Before that, whatever the policy, the text of a validation error or of
    any type given to
    :func:`~tempest_common.redaction.register_exception_describer` becomes
    its summary, in every exception of the chain and in the frames' ``vars``,
    even where Sentry cut it. An error that arrives only as text, as in
    ``logger.error(f"refused: {error}")``, has its ``input_value`` hidden;
    there a validator's message that quotes the value stays, because the
    input it would be compared with is gone.

    A refused value that sits in a local variable under a harmless name is
    not recognised: Sentry sends the frames' variables as they are.

    Pass it as ``sentry_sdk.init(before_send=make_sentry_before_send())``.
    It runs after Sentry's own scrubber and adds to it; it does not replace
    it.

    Args:
        policy (RedactionPolicy | None): What to redact. ``None`` uses the
            default keys and patterns (e-mail, ``Bearer``, JWT, tempest-fastapi-sdk's
            capability URLs) plus the ``session`` key fragment and
            :data:`SECRET_KEY_PATTERN`, written as :data:`SENTRY_FILTERED`.
            Either way, a header pair such as ``["b'cookie'", "b'...'"]``
            or ``["b'x-token'", "b'...'"]`` has its value replaced, because
            its name is sensitive.

    Returns:
        SentryBeforeSend: The callback. It returns the event it was given,
        never ``None``.

    Examples:
        >>> before_send = make_sentry_before_send()
        >>> event = {"message": "Authorization: Bearer abc123"}
        >>> before_send(event, {})["message"]
        'Authorization: [Filtered]'
    """
    active = policy or RedactionPolicy(
        extra_keys=_SENTRY_EXTRA_KEYS,
        extra_patterns=(SECRET_KEY_PATTERN,),
        replacement=SENTRY_FILTERED,
    )

    def before_send[E: Mapping[str, object]](event: E, hint: object, /) -> E:
        """Redact ``event`` in place, leaving its ``_meta`` alone.

        Args:
            event (E): The event ``sentry_sdk`` is about to send.
            hint (object): Sentry's hint dict, read for its ``exc_info``.

        Returns:
            E: ``event`` itself, redacted.
        """
        error = _exception_of(hint)
        refused = _RefusedValues(
            keys=(),
            patterns=(),
            replacement=active.replacement,
            quoted={} if error is None else _quoted_texts(error),
        )
        if not isinstance(event, MutableMapping):
            return active.redact_in_place(refused.redact_in_place(event))
        meta = event.pop(SENTRY_META_KEY, None)
        active.redact_in_place(refused.redact_in_place(event))
        if meta is not None:
            event[SENTRY_META_KEY] = meta
        return event

    return before_send


__all__: list[str] = [
    "SENTRY_FILTERED",
    "SENTRY_META_KEY",
    "SentryBeforeSend",
    "make_sentry_before_send",
]
