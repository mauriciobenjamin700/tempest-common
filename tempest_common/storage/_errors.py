"""Translate the errors of ``minio`` and ``urllib3`` into framework-free errors.

Every call :class:`~tempest_common.storage.AsyncS3Client` makes to the
blocking ``Minio`` client runs through :func:`run_s3` (in a thread) or, for
calls that must stay on the caller's thread, :func:`call_s3`.
:func:`call_s3` is the single place an upstream error is translated, and
every translated error is constructed through
:func:`tempest_common.errors.make_error` so a web layer's registered
subclass is what comes out.

The ``minio`` and ``urllib3`` imports are lazy: they run only on the error
path, and an error that is neither theirs nor already translated passes
through untouched.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Final

from tempest_common.errors import make_error
from tempest_common.storage.errors import (
    StorageError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
)

S3_NOT_FOUND_CODES: Final[frozenset[str]] = frozenset(
    {"NoSuchKey", "NoSuchObject", "NoSuchVersion"}
)
"""S3 codes that answer ``404``: the named object is not there."""

S3_UNAVAILABLE_CODES: Final[frozenset[str]] = frozenset(
    {
        "InternalError",
        "RequestTimeout",
        "ServiceUnavailable",
        "SlowDown",
        "XMinioServerNotInitialized",
    }
)
"""S3 codes that answer ``503``: the store is down or asks to retry later."""

UNAVAILABLE_HTTP_STATUSES: Final[frozenset[int]] = frozenset({500, 502, 503, 504})
"""Statuses of a non-S3 answer (``ServerError``, ``InvalidResponseError``)
that answer ``503``."""


def _make_storage_error(
    error_class: type[StorageError],
    *,
    s3_code: str | None = None,
) -> StorageError:
    """Build a storage error through :func:`make_error` without leaking ``s3_code``.

    ``s3_code`` is assigned on the instance after construction so
    ``details`` remains empty and registered HTTP subclasses do not expose
    upstream codes in response bodies.

    Args:
        error_class (type[StorageError]): The framework-free class to build.
        s3_code (str | None): Optional upstream S3 error code.

    Returns:
        StorageError: The built error or its registered subclass.
    """
    error = make_error(error_class)
    error.s3_code = s3_code
    return error


def translate_storage_error(exc: BaseException) -> StorageError | None:
    """Map one upstream error to the :class:`StorageError` it means.

    Rules, in order:

    * ``minio.error.S3Error`` with a code in :data:`S3_NOT_FOUND_CODES` is
      :class:`StorageObjectNotFoundError` (``404``); with a code in
      :data:`S3_UNAVAILABLE_CODES` it is
      :class:`StorageUnavailableError` (``503``); any other code is
      :class:`StorageError` (``502``).
    * ``minio.error.ServerError`` and ``minio.error.InvalidResponseError``
      are ``503`` for a status in :data:`UNAVAILABLE_HTTP_STATUSES` and
      ``502`` otherwise.
    * Every ``urllib3.exceptions.HTTPError`` is ``503``.

    Args:
        exc (BaseException): What the ``Minio`` call raised.

    Returns:
        StorageError | None: The exception to raise in its place, or
        ``None`` when ``exc`` is not an upstream storage error.
    """
    try:
        from minio.error import InvalidResponseError, S3Error, ServerError
        from urllib3.exceptions import HTTPError
    except ImportError:
        return None
    if isinstance(exc, S3Error):
        code: str | None = exc.code
        if code in S3_NOT_FOUND_CODES:
            return _make_storage_error(StorageObjectNotFoundError, s3_code=code)
        if code in S3_UNAVAILABLE_CODES:
            return _make_storage_error(StorageUnavailableError, s3_code=code)
        return _make_storage_error(StorageError, s3_code=code)
    if isinstance(exc, ServerError | InvalidResponseError):
        status: object = (
            exc.status_code
            if isinstance(exc, ServerError)
            else getattr(exc, "_code", None)
        )
        if status in UNAVAILABLE_HTTP_STATUSES:
            return _make_storage_error(StorageUnavailableError)
        return _make_storage_error(StorageError)
    if isinstance(exc, HTTPError):
        return _make_storage_error(StorageUnavailableError)
    return None


def call_s3[**P, T](func: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs) -> T:
    """Call ``func`` here, translating its errors.

    The translated error is raised ``from`` the upstream one so logs keep
    the original cause while responses carry none of the internal details.

    Args:
        func (Callable[P, T]): The ``Minio`` callable.
        *args (P.args): Positional arguments for ``func``.
        **kwargs (P.kwargs): Keyword arguments for ``func``.

    Returns:
        T: What ``func`` returned.

    Raises:
        StorageError: Or a subclass, when ``func`` raised an error of
            ``minio`` or ``urllib3``.
    """
    try:
        return func(*args, **kwargs)
    except Exception as exc:
        translated = translate_storage_error(exc)
        if translated is None:
            raise
        raise translated from exc


async def run_s3[**P, T](
    func: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs
) -> T:
    """Run a blocking ``Minio`` call in a thread, translating its errors.

    :func:`asyncio.to_thread` over :func:`call_s3`.

    Args:
        func (Callable[P, T]): The blocking callable.
        *args (P.args): Positional arguments for ``func``.
        **kwargs (P.kwargs): Keyword arguments for ``func``.

    Returns:
        T: What ``func`` returned.

    Raises:
        StorageError: Or a subclass, when ``func`` raised an error of
            ``minio`` or ``urllib3``.
    """
    return await asyncio.to_thread(call_s3, func, *args, **kwargs)


__all__: list[str] = [
    "S3_NOT_FOUND_CODES",
    "S3_UNAVAILABLE_CODES",
    "UNAVAILABLE_HTTP_STATUSES",
    "call_s3",
    "run_s3",
    "translate_storage_error",
]
