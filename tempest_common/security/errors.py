"""The specific errors :mod:`tempest_common.security` raises.

Each class copies one ``tempest-fastapi-sdk`` exception -- its category,
``code`` and default message -- without inheriting from any framework (names from
``tempest-fastapi-sdk`` 1.3.3):

* :class:`PasswordTooLongError` -- ``PasswordTooLongException``,
  ``422`` ``VALIDATION_ERROR``;
* :class:`InvalidTokenError` -- ``InvalidTokenException``, ``401``
  ``INVALID_TOKEN``;
* :class:`ExpiredTokenError` -- ``ExpiredTokenException``, ``401``
  ``TOKEN_EXPIRED``;
* :class:`InvalidSignedURLError` -- ``InvalidSignedURLException``,
  ``403`` ``SIGNED_URL_INVALID``;
* :class:`ExpiredSignedURLError` -- ``ExpiredSignedURLException``,
  ``403`` ``SIGNED_URL_EXPIRED``.

The modules of this package never raise them directly: they call
:func:`tempest_common.errors.make_error`, so a web layer that registers its
own subclass (:func:`tempest_common.errors.register_error_class`) gets that
subclass instead, and ``except PasswordTooLongError`` still catches it.

The attempt throttle raises the category class
:class:`~tempest_common.errors.TooManyRequestsError` itself, which is why it
has no class here.
"""

from __future__ import annotations

from tempest_common.errors.base import (
    ForbiddenError,
    InvalidInputError,
    UnauthorizedError,
)


class PasswordTooLongError(InvalidInputError, ValueError):
    """A password is above bcrypt's 72-byte input limit.

    :meth:`~tempest_common.security.PasswordUtils.hash` raises it before
    bcrypt sees the input. The limit is in UTF-8 **bytes**, so an accented
    letter costs two and an emoji four. ``details`` carries ``max_bytes``
    (the limit) and ``length_bytes`` (the password's length).

    ``code`` is the generic ``VALIDATION_ERROR``, as in
    ``tempest-fastapi-sdk``: what tells this refusal apart is the catalog
    key ``PASSWORD_TOO_LONG``
    (:attr:`~tempest_common.security.PasswordViolationCodeEnum.PASSWORD_TOO_LONG`).
    Also a :class:`ValueError`, the type bcrypt itself raises past the
    limit, so an ``except ValueError`` around the call keeps catching it.
    """

    message: str = "password must be at most 72 bytes"
    code: str = "VALIDATION_ERROR"


class InvalidTokenError(UnauthorizedError):
    """A JWT failed signature or claim validation (``401``)."""

    message: str = "Invalid token"
    code: str = "INVALID_TOKEN"


class ExpiredTokenError(UnauthorizedError):
    """A JWT's ``exp`` claim is in the past (``401``).

    Not a subclass of :class:`InvalidTokenError`, as in
    ``tempest-fastapi-sdk``: catch both to treat every refusal alike.
    """

    message: str = "Token expired"
    code: str = "TOKEN_EXPIRED"


class InvalidSignedURLError(ForbiddenError):
    """A signed URL is missing its parameters or fails the MAC (``403``).

    Covers every way the signature can be wrong -- a tampered path or
    ``expires``, another ``purpose``, another secret -- without telling
    them apart, so the refusal leaks nothing about which part was rejected.
    ``403`` and not ``401``: a signed URL is a capability, not a login, and
    no credential the client could send would fix it.
    """

    message: str = "Invalid signed URL"
    code: str = "SIGNED_URL_INVALID"


class ExpiredSignedURLError(ForbiddenError):
    """An authentic signed URL is past its ``expires`` instant (``403``).

    Raised only after the signature verified, so a forged ``expires`` is
    :class:`InvalidSignedURLError`, never this one. The distinct ``code``
    lets a client tell "ask for a fresh URL" from "this link was tampered
    with".
    """

    message: str = "Signed URL has expired"
    code: str = "SIGNED_URL_EXPIRED"


__all__: list[str] = [
    "ExpiredSignedURLError",
    "ExpiredTokenError",
    "InvalidSignedURLError",
    "InvalidTokenError",
    "PasswordTooLongError",
]
