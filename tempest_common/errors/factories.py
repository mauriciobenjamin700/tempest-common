"""The process-wide translation point between framework-free errors and a web layer.

Code that must not import a framework (this package, ``tempest-agents``)
never raises an ``HTTPException``. It builds the error through
:func:`make_error` and raises what comes back::

    raise make_error(ErrorKindEnum.NOT_FOUND, "voice not found")
    raise make_error(PasswordTooLongError, details={"max_bytes": 72})

What comes back depends on what is registered:

* **By kind** (:func:`register_error_factory`): any callable with the
  :class:`ErrorFactory` shape builds the error of that
  :class:`~tempest_common.errors.ErrorKindEnum`. This is the mechanism
  ``tempest-agents`` published first; its signature is unchanged, so it
  can re-export these names.
* **By class** (:func:`register_error_class`): a subclass of the
  framework-free class replaces it. ``tempest-fastapi-sdk`` declares
  ``class PasswordTooLongException(ValidationException,
  PasswordTooLongError)`` and registers ``PasswordTooLongError ->
  PasswordTooLongException``: the FastAPI user gets the SDK class and its
  ``422`` without ``register_exception_handlers``, and the Django user's
  ``except PasswordTooLongError`` still catches it, because the
  replacement must be a subclass.
* **Nothing**: the framework-free class itself.

Lookup order for a kind: its factory, then the class registered for its
category class (``DEFAULT_ERRORS[kind]``), then that category class. For
a class: its registered replacement, then the class. A specific class does
**not** fall back to its category's registration: that would return an
object its own ``except`` clause does not catch.

The registries are module state, one per process. Register once, at
import or startup, never per request. Both registration functions return
what they replaced, so a test can put it back.
"""

from __future__ import annotations

from typing import Any, Protocol, cast, overload

from tempest_common.errors.base import DEFAULT_ERRORS, ErrorKindEnum, TempestError


class ErrorFactory(Protocol):
    """Builds the exception raised for one :class:`ErrorKindEnum`.

    The shape is the constructor of ``tempest_fastapi_sdk``'s
    ``AppException`` subclasses, so such a class registers as is:
    ``register_error_factory(ErrorKindEnum.INVALID_INPUT,
    ValidationException)``.
    """

    def __call__(
        self,
        message: str,
        /,
        *,
        code: str | None,
        details: dict[str, Any],
    ) -> BaseException:
        """Build the exception.

        Args:
            message (str): Human-readable explanation.
            code (str | None): The raise site's ``code``; ``None`` means
                "use your default".
            details (dict[str, Any]): Context attached by the raise site.

        Returns:
            BaseException: The exception the caller raises.
        """
        ...


_FACTORIES: dict[ErrorKindEnum, ErrorFactory] = {}
"""Kind -> factory. Process-wide; read by :func:`make_error`."""

_CLASS_FACTORIES: dict[type[TempestError], type[TempestError]] = {}
"""Framework-free class -> its registered subclass. Process-wide."""


def register_error_factory(
    kind: ErrorKindEnum, factory: ErrorFactory | None
) -> ErrorFactory | None:
    """Make :func:`make_error` build ``kind`` errors with ``factory``.

    Args:
        kind (ErrorKindEnum): The category to translate.
        factory (ErrorFactory | None): The builder; ``None`` removes the
            registration.

    Returns:
        ErrorFactory | None: The factory registered before, so a caller
        (a test, typically) can restore it.
    """
    previous = _FACTORIES.pop(kind, None)
    if factory is not None:
        _FACTORIES[kind] = factory
    return previous


def register_error_class[E: TempestError](
    error_class: type[E], replacement: type[E] | None
) -> type[E] | None:
    """Make :func:`make_error` build ``replacement`` instead of ``error_class``.

    ``replacement`` is constructed as ``replacement(message, code=...,
    details=...)``, which is the constructor of ``TempestError`` and of
    ``tempest_fastapi_sdk``'s ``AppException``.

    Args:
        error_class (type[E]): The framework-free class a raise site
            names, a :class:`~tempest_common.errors.TempestError`
            subclass.
        replacement (type[E] | None): A subclass of ``error_class``;
            ``None`` removes the registration.

    Returns:
        type[E] | None: The class registered before, so a caller can
        restore it.

    Raises:
        TypeError: When ``error_class`` is not a ``TempestError``
            subclass, or ``replacement`` is not a subclass of
            ``error_class`` -- the ``except error_class`` a framework-free
            caller wrote would stop catching what the raise site raises.
    """
    declared: object = error_class
    if not (isinstance(declared, type) and issubclass(declared, TempestError)):
        msg = f"{error_class!r} is not a TempestError subclass"
        raise TypeError(msg)
    if replacement is not None and not (
        isinstance(replacement, type) and issubclass(replacement, error_class)
    ):
        msg = (
            f"{replacement!r} must subclass {error_class.__qualname__}, so "
            f"`except {error_class.__qualname__}` keeps catching it"
        )
        raise TypeError(msg)
    previous = _CLASS_FACTORIES.pop(error_class, None)
    if replacement is not None:
        _CLASS_FACTORIES[error_class] = replacement
    return cast("type[E] | None", previous)


def _build[E: TempestError](
    error_class: type[E],
    message: str | None,
    code: str | None,
    details: dict[str, Any],
) -> E:
    """Build ``error_class`` or its registered replacement.

    The class defaults of ``error_class`` fill a missing ``message`` and
    ``code``, so the replacement answers with the framework-free class's
    code even if it declares another one (or inherits a generic one
    first in its MRO).

    Args:
        error_class (type[E]): The framework-free class.
        message (str | None): The raise site's message.
        code (str | None): The raise site's code.
        details (dict[str, Any]): The raise site's context, already copied.

    Returns:
        E: The built error.
    """
    target = cast("type[E]", _CLASS_FACTORIES.get(error_class, error_class))
    return target(
        message if message is not None else error_class.message,
        code=code if code is not None else error_class.code,
        details=details,
    )


@overload
def make_error[E: TempestError](
    kind: type[E],
    message: str | None = None,
    *,
    code: str | None = None,
    details: dict[str, Any] | None = None,
) -> E: ...


@overload
def make_error(
    kind: ErrorKindEnum,
    message: str | None = None,
    *,
    code: str | None = None,
    details: dict[str, Any] | None = None,
) -> BaseException: ...


def make_error(
    kind: ErrorKindEnum | type[TempestError],
    message: str | None = None,
    *,
    code: str | None = None,
    details: dict[str, Any] | None = None,
) -> BaseException:
    """Build the exception to raise for a category or a specific class.

    The caller raises it (``raise make_error(...) from exc``), so chaining
    and the type checker's control flow keep working at the raise site.

    Args:
        kind (ErrorKindEnum | type[TempestError]): The category of the
            failure, or the framework-free class to raise.
        message (str | None): Human-readable explanation; ``None`` keeps
            the class default.
        code (str | None): Machine identifier. For a class, ``None``
            keeps that class's ``code``; for a kind with a factory, the
            factory receives ``None`` and applies its own default.
        details (dict[str, Any] | None): Context for the caller, copied.

    Returns:
        BaseException: For a class, an instance of it (or of its
        registered subclass), and the type checker sees that class. For
        a kind, whatever its factory returns, else the category class
        (or its registered subclass).
    """
    context: dict[str, Any] = dict(details or {})
    if not isinstance(kind, ErrorKindEnum):
        return _build(kind, message, code, context)
    category = DEFAULT_ERRORS[kind]
    factory = _FACTORIES.get(kind)
    if factory is not None:
        return factory(
            message if message is not None else category.message,
            code=code,
            details=context,
        )
    return _build(category, message, code, context)


__all__: list[str] = [
    "ErrorFactory",
    "make_error",
    "register_error_class",
    "register_error_factory",
]
