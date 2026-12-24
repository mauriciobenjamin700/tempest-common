"""Describe and log an exception without the value that caused it.

Some exceptions quote the data they refused. ``str(ValidationError)`` prints
``input_value='hunter2'``, and a database driver prints the row. A log record
that carries such an exception writes it twice: in the message and on the last
line of the traceback.

:func:`describe_exception` answers the text for the message and
:func:`safe_exc_info` the exception for ``exc_info=``::

    logger.error("charge failed: %s", describe_exception(exc),
                 exc_info=safe_exc_info(exc))

Which types quote data is a process-wide registry:
:func:`register_exception_describer` maps a type to the function that writes
its safe summary. pydantic's ``ValidationError`` is registered here; a package
that knows a database or a web framework registers its own types on import.
Nothing here changes the exception the application raised.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import Final, cast, get_args

from pydantic import ValidationError
from pydantic_core.core_schema import ErrorType

ExceptionRedactor = Callable[[BaseException], BaseException]
"""Map the exception a handler caught to the one its log record carries.

Receives the original exception and returns what goes into ``exc_info``: the
same object when there is nothing to hide, or a stand-in whose text is safe to
write to disk. Must not raise and must not mutate its argument.
:func:`safe_exc_info` has this shape.
"""

MAX_DESCRIBED_ERRORS: Final[int] = 20
"""Errors :func:`describe_validation_errors` writes before counting the rest."""

WITHHELD_VALIDATION_MESSAGE: Final[str] = "message withheld: it repeats the input"
"""What replaces a validation message that quotes the refused value."""

_MAX_INPUT_VALUES: Final[int] = 10_000
"""Values of the input compared with a message before giving up on it."""

_SHORT_VALUE: Final[int] = 4
"""Below this many letters and digits a value must stand alone in the message.

``1`` is inside ``10`` and ``SP`` is inside ``resposta`` without being quoted.
A longer value counts wherever it is, even glued to other letters.
"""

_RUN: Final[re.Pattern[str]] = re.compile(r"\d+|[^\W\d_]+")
"""One run of digits or of letters: ``cvv123`` is ``cvv`` and ``123``."""

_ECHOING_ERROR_TYPES: Final[frozenset[str]] = frozenset(
    {
        "assertion_error",
        "get_attribute_error",
        "iteration_error",
        "mapping_type",
        "union_tag_invalid",
        "value_error",
    }
)
"""pydantic error types whose message carries text built from the input.

The other built-in ones are fixed templates over the constraint (``String
should have at least 8 characters``). A type that is not built in comes from a
``PydanticCustomError`` and is checked like these.
"""

_TEMPLATE_ERROR_TYPES: Final[frozenset[str]] = (
    frozenset(get_args(ErrorType)) - _ECHOING_ERROR_TYPES
)
"""pydantic error types whose message never repeats the input."""


class RedactedError(Exception):
    """Stand-in for one link of an exception chain, safe to log.

    The traceback module formats an exception from its type, its text, its
    frames and its ``__cause__``/``__context__`` links. A stand-in keeps the
    frames (``__traceback__`` is the original's, so every ``File ..., line
    ...`` entry is unchanged) and the chain shape, and replaces only the text.
    The original type is not lost: it opens the text, as
    ``sqlalchemy.exc.IntegrityError: ...``.

    Attributes:
        original_type (str): Dotted name of the type this link stands in for.
    """

    def __init__(self, original_type: str, text: str) -> None:
        """Build the stand-in.

        Args:
            original_type (str): Dotted name of the replaced type.
            text (str): What the log line says after the type.
        """
        super().__init__(f"{original_type}: {text}" if text else original_type)
        self.original_type: str = original_type


def dotted_type_name(error: BaseException) -> str:
    """Return the name the traceback module would print for ``error``.

    Args:
        error (BaseException): The exception to name.

    Returns:
        str: ``module.QualName``, or the bare qualified name for a builtin.
    """
    kind = type(error)
    if kind.__module__ in ("builtins", "__main__"):
        return kind.__qualname__
    return f"{kind.__module__}.{kind.__qualname__}"


def _comparable(text: str) -> str:
    """Reduce a text to its letters and digits, case folded.

    ``123.456.789-00`` and ``12345678900`` compare equal, so a message that
    quotes the normalized value is caught too.

    Args:
        text (str): The text.

    Returns:
        str: The reduced text.
    """
    return "".join(char for char in text.casefold() if char.isalnum())


def _short_runs(message: str) -> frozenset[str]:
    """Return the short texts that stand alone in a message.

    Neighbouring runs are joined too, so ``1-2-3`` yields ``123``.

    Args:
        message (str): The message.

    Returns:
        frozenset[str]: Each text of fewer than :data:`_SHORT_VALUE` letters
        and digits, case folded.
    """
    runs: list[str] = _RUN.findall(message.casefold())
    found: set[str] = set()
    for start in range(len(runs)):
        joined = ""
        for run in runs[start : start + _SHORT_VALUE]:
            joined += run
            if len(joined) >= _SHORT_VALUE:
                break
            found.add(joined)
    return frozenset(found)


def _is_field_name(key: object) -> bool:
    """Tell whether a mapping key reads as a field name instead of as data.

    Args:
        key (object): The key.

    Returns:
        bool: ``True`` for an identifier such as ``start_date``. ``False`` for
        an e-mail, a document number or anything that is not a string.
    """
    return isinstance(key, str) and key.isidentifier()


def _input_texts(value: object) -> Iterator[str]:
    """Walk an input and yield the text of every value inside it.

    A field name is not a value: ``loc`` already writes it, and a message such
    as ``start must come before end`` names two of them. Attribute names of an
    object are left out for the same reason.

    Args:
        value (object): What a validator received: a scalar, a mapping, a
            sequence or an object with attributes.

    Yields:
        str: The text of each scalar, and of each mapping key that does not
        read as a field name.
    """
    seen: set[int] = set()
    pending: list[object] = [value]
    while pending:
        current = pending.pop()
        if current is None or isinstance(current, bool):
            continue
        if isinstance(current, str):
            yield current
            continue
        if isinstance(current, bytes | bytearray):
            yield bytes(current).decode("utf-8", errors="ignore")
            continue
        if id(current) in seen:
            continue
        seen.add(id(current))
        attributes: object = getattr(current, "__dict__", None)
        if isinstance(current, Mapping):
            pending.extend(key for key in current if not _is_field_name(key))
            pending.extend(current.values())
        elif isinstance(current, list | tuple | set | frozenset):
            pending.extend(current)
        elif isinstance(attributes, dict) and attributes:
            pending.extend(attributes.values())
        else:
            yield _text_of(current)


def _repeats_input(message: str, value: object) -> bool:
    """Tell whether a message quotes any whole value of the refused input.

    Args:
        message (str): The validation message.
        value (object): The input the validation refused.

    Returns:
        bool: ``True`` when a value appears in the message, or when the input
        is too large to tell.
    """
    reduced = _comparable(message)
    alone = _short_runs(message)
    for count, text in enumerate(_input_texts(value)):
        if count >= _MAX_INPUT_VALUES:
            return True
        needle = _comparable(text)
        if needle:
            short = len(needle) < _SHORT_VALUE
            if needle in (alone if short else reduced):
                return True
        elif text.strip() and text.strip() in message:
            return True
    return False


def _one_line(text: str) -> str:
    """Keep a text on a single log line.

    Args:
        text (str): The text.

    Returns:
        str: The text with every run of whitespace as one space.
    """
    return " ".join(text.split())


def _describe_error_entry(entry: Mapping[str, object]) -> str:
    """Write one entry of ``errors()`` without its input or context.

    Args:
        entry (Mapping[str, object]): The entry.

    Returns:
        str: ``loc: message [type]``.
    """
    kind = str(entry.get("type", ""))
    message = _one_line(str(entry.get("msg", "")))
    if kind not in _TEMPLATE_ERROR_TYPES and _repeats_input(
        message, entry.get("input")
    ):
        message = WITHHELD_VALIDATION_MESSAGE
    loc: object = entry.get("loc", ())
    parts: Iterable[object] = loc if isinstance(loc, list | tuple) else (loc,)
    where = _one_line(".".join(str(part) for part in parts))
    return f"{where}: {message} [{kind}]" if where else f"{message} [{kind}]"


def describe_validation_errors(
    errors: Iterable[Mapping[str, object]],
    *,
    title: str | None = None,
) -> str:
    """Summarize the entries of ``errors()`` without the refused values.

    Takes what pydantic's ``ValidationError.errors()`` returns, which is also
    the shape of FastAPI's ``RequestValidationError.errors()``. Each entry
    keeps ``loc``, ``msg`` and ``type``; ``input`` and ``ctx`` are left out,
    because both carry the value. A message written by a validator of yours
    (``raise ValueError(...)``) is withheld when it quotes the input.

    Args:
        errors (Iterable[Mapping[str, object]]): The entries.
        title (str | None): What was being validated, such as the schema name.

    Returns:
        str: One line, such as ``UserCreateSchema: 1 validation error;
        password: String should have at least 8 characters
        [string_too_short]``.
    """
    entries: list[Mapping[str, object]] = list(errors)
    count = f"{len(entries)} validation error{'' if len(entries) == 1 else 's'}"
    parts: list[str] = [f"{title}: {count}" if title else count]
    described = entries[:MAX_DESCRIBED_ERRORS]
    parts.extend(_describe_error_entry(entry) for entry in described)
    if len(entries) > len(described):
        parts.append(f"and {len(entries) - len(described)} more")
    return "; ".join(parts)


def describe_validation_error(error: ValidationError) -> str:
    """Summarize a pydantic ``ValidationError`` without the refused values.

    Args:
        error (ValidationError): The error to summarize.

    Returns:
        str: One line, as :func:`describe_validation_errors` writes it, opened
        by the model name.
    """
    return describe_validation_errors(
        cast("list[Mapping[str, object]]", error.errors(include_url=False)),
        title=error.title,
    )


_DESCRIBERS: dict[type[BaseException], Callable[[BaseException], str]] = {}
"""Exception type to the function that writes its safe text. Process-wide."""


def register_exception_describer[E: BaseException](
    error_type: type[E],
    describe: Callable[[E], str] | None,
) -> Callable[[E], str] | None:
    """Declare that a type quotes data, and how to summarize it.

    Applies to the type and its subclasses, the most specific registration
    winning. From then on :func:`describe_exception` and :func:`safe_exc_info`
    write ``describe(error)`` in place of the error's own text.

    Args:
        error_type (type[E]): The exception type.
        describe (Callable[[E], str] | None): Writes the safe text, without
            the type name. ``None`` removes the registration.

    Returns:
        Callable[[E], str] | None: The function registered before, so a test
        can put it back.
    """
    previous = _DESCRIBERS.pop(error_type, None)
    if describe is not None:
        _DESCRIBERS[error_type] = cast("Callable[[BaseException], str]", describe)
    return cast("Callable[[E], str] | None", previous)


register_exception_describer(ValidationError, describe_validation_error)


def _text_of(value: object) -> str:
    """Return ``str(value)``, surviving a ``__str__`` that fails.

    Args:
        value (object): Usually an exception.

    Returns:
        str: The text, or the notice the traceback module writes.
    """
    try:
        return str(value)
    except Exception:
        return f"<{type(value).__name__} str() failed>"


def _summary(error: BaseException) -> str | None:
    """Return the safe text of a registered type.

    Args:
        error (BaseException): The exception.

    Returns:
        str | None: The text, or ``None`` when no registered type matches. A
        describer that fails answers a notice: logging must not raise, and the
        raw text must not come back.
    """
    for kind in type(error).__mro__:
        describe = _DESCRIBERS.get(kind)
        if describe is None:
            continue
        try:
            return describe(error)
        except Exception as failure:
            return f"text withheld: its describer raised {dotted_type_name(failure)}"
    return None


def _links(error: BaseException) -> list[BaseException]:
    """Return the exceptions directly reachable from ``error``.

    Args:
        error (BaseException): The link to expand.

    Returns:
        list[BaseException]: The cause, the context and, for an exception
        group, its members.
    """
    reachable: list[BaseException] = []
    if error.__cause__ is not None:
        reachable.append(error.__cause__)
    if error.__context__ is not None:
        reachable.append(error.__context__)
    if isinstance(error, BaseExceptionGroup):
        reachable.extend(error.exceptions)
    return reachable


def _renderings(raw: str) -> tuple[str, ...]:
    """Write a text the ways it shows up inside another one.

    ``f"{error}"`` copies it as it is. ``f"{error!r}"``, a ``KeyError`` and a
    list of errors go through ``repr``, which escapes line breaks and, when
    the text has both kinds of quote, the single ones.

    Args:
        raw (str): The text of an exception.

    Returns:
        tuple[str, ...]: The text, and its two escaped forms.
    """
    parts = [repr(part)[1:-1] for part in raw.split("'")]
    return raw, "'".join(parts), "\\'".join(parts)


def _quoted_texts(error: BaseException) -> dict[str, str]:
    """Collect the raw texts to hide anywhere in ``error``'s graph.

    A wrapper such as ``raise GatewayError(f"refused: {exc}") from exc``
    carries the whole text of the exception below it, so hiding that link
    alone is not enough.

    Args:
        error (BaseException): Where to start.

    Returns:
        dict[str, str]: Raw text to safe summary, longest first. The text of
        what caused a registered error is in it too: a driver's exception says
        the same sentence. Empty when nothing in the graph is registered.
    """
    found: dict[str, str] = {}
    seen: set[int] = set()
    pending: list[BaseException] = [error]
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        pending.extend(_links(current))
        summary = _summary(current)
        if summary is None:
            continue
        below: BaseException | None = current
        visited: set[int] = set()
        while below is not None and id(below) not in visited:
            visited.add(id(below))
            for text in (_text_of(below), repr(below)):
                if text.strip():
                    for raw in _renderings(text):
                        found.setdefault(raw, summary)
            below = below.__cause__
    return dict(sorted(found.items(), key=lambda item: len(item[0]), reverse=True))


def _hide(text: str, quoted: Mapping[str, str]) -> str:
    """Replace every quoted raw text by its summary, in one pass.

    Args:
        text (str): The text of an exception that is not registered.
        quoted (Mapping[str, str]): What :func:`_quoted_texts` collected.

    Returns:
        str: The text, safe to log.
    """
    if not quoted:
        return text
    pattern = "|".join(re.escape(raw) for raw in quoted)
    return re.sub(pattern, lambda match: quoted[match.group()], text)


def _rebuild(
    error: BaseException,
    quoted: Mapping[str, str],
    memo: dict[int, Exception],
) -> Exception:
    """Build the safe-to-log copy of one link and everything it reaches.

    A registered type becomes a :class:`RedactedError` carrying its summary,
    and its own chain and notes are dropped: what lies below it (a driver's
    exception) repeats the same data. Any other link is rebuilt, notes
    included, so its ``__cause__`` can point at the redacted copy; the original
    is never mutated. An exception group is rebuilt as a group, member by
    member.

    Every copy is an ``Exception``, even when the original is a bare
    ``BaseException`` such as ``KeyboardInterrupt``. That is what lets a
    ``BaseExceptionGroup`` holding one be rebuilt as an ``ExceptionGroup``,
    which refuses non-``Exception`` members.

    Args:
        error (BaseException): The link to copy.
        quoted (Mapping[str, str]): What :func:`_quoted_texts` collected.
        memo (dict[int, Exception]): Copies already built, by the original's
            ``id``, which keeps a cyclic chain from recursing forever.

    Returns:
        Exception: The copy, with the original's frames.
    """
    known = memo.get(id(error))
    if known is not None:
        return known
    copy: Exception
    name = dotted_type_name(error)
    summary = _summary(error)
    if summary is not None:
        copy = RedactedError(name, summary)
        memo[id(error)] = copy
        copy.__suppress_context__ = True
        return copy.with_traceback(error.__traceback__)
    if isinstance(error, BaseExceptionGroup):
        members: list[Exception] = [
            _rebuild(member, quoted, memo) for member in error.exceptions
        ]
        copy = ExceptionGroup(f"{name}: {_hide(error.message, quoted)}", members)
    else:
        copy = RedactedError(name, _hide(_text_of(error), quoted))
    memo[id(error)] = copy
    for note in getattr(error, "__notes__", ()):
        copy.add_note(_hide(str(note), quoted))
    copy.__suppress_context__ = error.__suppress_context__
    if error.__cause__ is not None:
        copy.__cause__ = _rebuild(error.__cause__, quoted, memo)
    if error.__context__ is not None:
        copy.__context__ = _rebuild(error.__context__, quoted, memo)
    return copy.with_traceback(error.__traceback__)


def describe_exception(error: BaseException) -> str:
    """Return the text to log for an exception, without the refused value.

    It is what the last line of the traceback says: the type and the message.
    A registered type (:func:`register_exception_describer`) says its summary
    instead, and an exception that quotes the text of a registered one below
    it (``f"refused: {exc}"``) has that part replaced.

    Args:
        error (BaseException): The exception to describe.

    Returns:
        str: ``type: text``, or the type alone when there is no text.

    Examples:
        >>> describe_exception(RuntimeError("gateway timeout"))
        'RuntimeError: gateway timeout'
    """
    name = dotted_type_name(error)
    text = _summary(error)
    if text is None:
        text = _hide(_text_of(error), _quoted_texts(error))
    return f"{name}: {text}" if text else name


def safe_exc_info(error: BaseException) -> BaseException:
    """Return the exception to pass as ``exc_info=``, traceback included.

    Walks the ``__cause__``/``__context__`` chain and the members of exception
    groups. When none is of a registered type the original comes back
    untouched, so any other failure logs exactly as before. Otherwise the
    chain is rebuilt from :class:`RedactedError` links that keep every frame
    and replace only the text.

    What a registered error carries besides its summary is lost, on purpose:
    its notes (``add_note``) and the chain below it, which repeats its data.

    Args:
        error (BaseException): The exception a handler caught.

    Returns:
        BaseException: ``error`` itself, or its redacted copy.
    """
    quoted = _quoted_texts(error)
    if not quoted:
        return error
    return _rebuild(error, quoted, {})


__all__: list[str] = [
    "MAX_DESCRIBED_ERRORS",
    "WITHHELD_VALIDATION_MESSAGE",
    "ExceptionRedactor",
    "RedactedError",
    "describe_exception",
    "describe_validation_error",
    "describe_validation_errors",
    "dotted_type_name",
    "register_exception_describer",
    "safe_exc_info",
]
