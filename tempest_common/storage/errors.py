"""Framework-free errors raised by :mod:`tempest_common.storage`.

Each class mirrors one ``tempest-fastapi-sdk`` exception (its HTTP status,
``code`` and default message) without inheriting from any web framework:

* :class:`StorageError` -- ``StorageException``, ``502`` ``STORAGE_ERROR``;
* :class:`StorageUnavailableError` -- ``StorageUnavailableException``,
  ``503`` ``STORAGE_UNAVAILABLE``;
* :class:`StorageObjectNotFoundError` -- ``StorageObjectNotFoundException``,
  ``404`` ``STORAGE_OBJECT_NOT_FOUND`` (also :class:`FileNotFoundError`);
* :class:`StorageIntegrityError` -- ``StorageIntegrityException``, ``500``
  ``STORAGE_INTEGRITY_ERROR``;
* :class:`IntegrationDisabledError` -- ``IntegrationDisabledException``,
  ``503`` ``INTEGRATION_DISABLED``;
* :class:`TusInvalidHeaderError` -- ``TusInvalidHeaderException``, ``400``
  ``TUS_HEADER_INVALID``.

Modules in this package never raise these classes directly: they call
:func:`tempest_common.errors.make_error`, so a web layer that registers its
own subclass (:func:`tempest_common.errors.register_error_class`) receives
that subclass instead, and ``except StorageError`` still catches it.

``write_stream`` reuses :class:`~tempest_common.errors.PayloadTooLargeError`
(``413`` ``FILE_TOO_LARGE``), which the SDK's ``FileTooLargeException``
already subclasses and registers.
"""

from __future__ import annotations

from typing import Any

from tempest_common.errors.base import (
    InvalidInputError,
    NotFoundError,
    TempestError,
)


class StorageError(TempestError):
    """Raised when the object store refuses or fails an operation (``502``).

    ``s3_code`` holds the upstream S3 error code (for example
    ``"InvalidAccessKeyId"`` or ``"NoSuchBucket"``) on the instance only;
    it is intentionally kept out of ``details`` so an HTTP envelope never
    exposes internal store facts.

    Attributes:
        s3_code (str | None): The S3 error code reported by the store, or
            ``None`` when no S3 error document was returned.
    """

    status_code: int = 502
    message: str = "The storage backend refused the request"
    code: str = "STORAGE_ERROR"

    def __init__(
        self,
        message: str | None = None,
        /,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        s3_code: str | None = None,
    ) -> None:
        """Initialize the error.

        Args:
            message (str | None): Human-readable explanation; ``None``
                keeps the class default.
            code (str | None): Override the class-level ``code``.
            details (dict[str, Any] | None): Context dict, copied.
            s3_code (str | None): Upstream S3 code kept on the instance.
        """
        super().__init__(message, code=code, details=details)
        self.s3_code: str | None = s3_code


class StorageUnavailableError(StorageError):
    """Raised when the object store cannot be reached or is overloaded (``503``)."""

    status_code: int = 503
    message: str = "The storage backend is unavailable; try again later"
    code: str = "STORAGE_UNAVAILABLE"


class StorageObjectNotFoundError(StorageError, NotFoundError, FileNotFoundError):
    """Raised when the named object is not in the bucket (``404``).

    Subclasses :class:`StorageError`, :class:`NotFoundError` and
    :class:`FileNotFoundError`, so code catching any of those three handles
    a missing object across S3, local disk and in-memory fakes.
    """

    status_code: int = 404
    message: str = "The requested object was not found"
    code: str = "STORAGE_OBJECT_NOT_FOUND"


class StorageIntegrityError(TempestError):
    """Raised when a stored object is not what it should be (``500``).

    An encrypted object that fails authentication or parsing, or a copy that
    differs from its source. ``details`` carries ``reason`` only
    (``"authentication"``, ``"format"``, ``"unknown_key"``, ``"plaintext"``
    or ``"copy_mismatch"``) -- never the bucket, key or file bytes.

    Attributes:
        reason (str): Which integrity check failed.
        failed_keys (tuple[str, ...]): Set by ``encrypt_existing`` and
            ``reencrypt`` of the local store to every key they could not
            rewrite, and by ``copy_storage`` to the key whose copy differs,
            so the operator can find them. Kept out of
            ``details`` -- and so out of any HTTP response built from it.
            Empty everywhere else.
    """

    status_code: int = 500
    message: str = "The stored object failed its integrity check"
    code: str = "STORAGE_INTEGRITY_ERROR"

    def __init__(
        self,
        message: str | None = None,
        /,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the error and read ``reason`` from ``details``.

        Args:
            message (str | None): Human-readable explanation; ``None``
                keeps the class default.
            code (str | None): Override the class-level ``code``.
            details (dict[str, Any] | None): Context dict; ``reason`` is
                copied into the :attr:`reason` attribute.
        """
        super().__init__(message, code=code, details=details)
        reason: object = self.details.get("reason", "")
        self.reason: str = str(reason)
        self.failed_keys: tuple[str, ...] = ()


class IntegrationDisabledError(TempestError):
    """Raised when code calls an integration that was disabled (``503``).

    ``details`` carries ``integration`` (for example ``"storage"``).

    Attributes:
        integration (str): Name of the disabled integration.
    """

    status_code: int = 503
    message: str = "This integration is disabled in this environment"
    code: str = "INTEGRATION_DISABLED"

    def __init__(
        self,
        message: str | None = None,
        /,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the error and read ``integration`` from ``details``.

        Args:
            message (str | None): Human-readable explanation; ``None``
                keeps the class default.
            code (str | None): Override the class-level ``code``.
            details (dict[str, Any] | None): Context dict; ``integration``
                is copied into the :attr:`integration` attribute.
        """
        super().__init__(message, code=code, details=details)
        integration: object = self.details.get("integration", "")
        self.integration: str = str(integration)


class TusInvalidHeaderError(InvalidInputError):
    """Raised when a tus protocol header is missing or malformed (``400``).

    ``details["header"]`` names the offending header (for example
    ``"Upload-Metadata"``).
    """

    status_code: int = 400
    message: str = "Invalid tus header"
    code: str = "TUS_HEADER_INVALID"


__all__: list[str] = [
    "IntegrationDisabledError",
    "StorageError",
    "StorageIntegrityError",
    "StorageObjectNotFoundError",
    "StorageUnavailableError",
    "TusInvalidHeaderError",
]
