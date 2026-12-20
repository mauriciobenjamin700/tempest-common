"""Error registration bridge tests for :mod:`tempest_common.storage`."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from tempest_common.errors import (
    InvalidInputError,
    NotFoundError,
    PayloadTooLargeError,
    TempestError,
    make_error,
    register_error_class,
)
from tempest_common.storage import (
    AsyncS3Client,
    IntegrationDisabledError,
    LocalObjectStorageClient,
    StorageError,
    StorageIntegrityError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
    TusInvalidHeaderError,
)
from tempest_common.storage.tus import parse_upload_metadata


class FakeStarletteHTTPException(Exception):  # noqa: N818
    """Minimal stand-in for ``starlette.exceptions.HTTPException``."""

    def __init__(
        self,
        status_code: int,
        detail: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.detail = detail


class FakeAppException(FakeStarletteHTTPException):
    """Minimal stand-in for ``tempest_fastapi_sdk.exceptions.AppException``."""

    status_code: int = 500
    message: str = "Internal server error"
    code: str = "INTERNAL_SERVER_ERROR"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        cls = type(self)
        self.code = code if code is not None else cls.code
        self.details: dict[str, Any] = dict(details or {})
        self.message = message if message is not None else cls.message
        super().__init__(
            status_code=status_code if status_code is not None else cls.status_code,
            detail=self.message,
        )


class FakeStorageException(FakeAppException, StorageError):  # noqa: N818
    status_code: int = 502
    message: str = "The storage backend refused the request"
    code: str = "STORAGE_ERROR"


class FakeStorageUnavailableException(  # noqa: N818
    FakeStorageException, StorageUnavailableError
):
    status_code: int = 503
    message: str = "The storage backend is unavailable; try again later"
    code: str = "STORAGE_UNAVAILABLE"


class FakeStorageObjectNotFoundException(  # noqa: N818
    FakeStorageException, StorageObjectNotFoundError
):
    status_code: int = 404
    message: str = "The requested object was not found"
    code: str = "STORAGE_OBJECT_NOT_FOUND"


class FakeStorageIntegrityException(FakeAppException, StorageIntegrityError):  # noqa: N818
    status_code: int = 500
    message: str = "The stored object failed its integrity check"
    code: str = "STORAGE_INTEGRITY_ERROR"


class FakeIntegrationDisabledException(  # noqa: N818
    FakeAppException, IntegrationDisabledError
):
    status_code: int = 503
    message: str = "This integration is disabled in this environment"
    code: str = "INTEGRATION_DISABLED"


class FakeTusInvalidHeaderException(FakeAppException, TusInvalidHeaderError):  # noqa: N818
    status_code: int = 400
    message: str = "Invalid tus header"
    code: str = "TUS_HEADER_INVALID"


class FakeFileTooLargeException(FakeAppException, PayloadTooLargeError):  # noqa: N818
    status_code: int = 413
    message: str = "File too large"
    code: str = "FILE_TOO_LARGE"


CASES: list[tuple[type[TempestError], type[FakeAppException], int, str]] = [
    (StorageError, FakeStorageException, 502, "STORAGE_ERROR"),
    (
        StorageUnavailableError,
        FakeStorageUnavailableException,
        503,
        "STORAGE_UNAVAILABLE",
    ),
    (
        StorageObjectNotFoundError,
        FakeStorageObjectNotFoundException,
        404,
        "STORAGE_OBJECT_NOT_FOUND",
    ),
    (
        StorageIntegrityError,
        FakeStorageIntegrityException,
        500,
        "STORAGE_INTEGRITY_ERROR",
    ),
    (
        IntegrationDisabledError,
        FakeIntegrationDisabledException,
        503,
        "INTEGRATION_DISABLED",
    ),
    (TusInvalidHeaderError, FakeTusInvalidHeaderException, 400, "TUS_HEADER_INVALID"),
]


@pytest.mark.parametrize(("base_cls", "web_cls", "status", "code"), CASES)
def test_unregistered_returns_common_class(
    base_cls: type[TempestError],
    web_cls: type[FakeAppException],
    status: int,
    code: str,
) -> None:
    del web_cls
    error = make_error(base_cls, "boom", details={"k": "v"})
    assert type(error) is base_cls
    assert error.status_code == status
    assert error.code == code
    assert error.message == "boom"
    assert error.details == {"k": "v"}


@pytest.mark.parametrize(("base_cls", "web_cls", "status", "code"), CASES)
def test_registered_returns_replacement_preserving_contract(
    base_cls: type[TempestError],
    web_cls: type[FakeAppException],
    status: int,
    code: str,
) -> None:
    register_error_class(base_cls, web_cls)
    error = make_error(base_cls, "boom", details={"k": "v"})
    assert type(error) is web_cls
    assert isinstance(error, base_cls)
    assert isinstance(error, FakeStarletteHTTPException)
    assert error.status_code == status
    assert error.code == code
    assert error.message == "boom"
    assert error.details == {"k": "v"}


def test_storage_object_not_found_hierarchy() -> None:
    assert issubclass(StorageObjectNotFoundError, StorageError)
    assert issubclass(StorageObjectNotFoundError, NotFoundError)
    assert issubclass(StorageObjectNotFoundError, FileNotFoundError)
    assert issubclass(FakeStorageObjectNotFoundException, FileNotFoundError)
    assert issubclass(FakeStorageObjectNotFoundException, NotFoundError)
    assert issubclass(TusInvalidHeaderError, InvalidInputError)


def test_disabled_s3_client_uses_registered_class() -> None:
    register_error_class(IntegrationDisabledError, FakeIntegrationDisabledException)
    client = AsyncS3Client("h:9000", "ak", "sk", enabled=False)
    with pytest.raises(IntegrationDisabledError) as caught:
        _ = client.client
    assert type(caught.value) is FakeIntegrationDisabledException
    assert caught.value.details == {"integration": "storage"}
    assert caught.value.code == "INTEGRATION_DISABLED"


def test_tus_metadata_uses_registered_class() -> None:
    register_error_class(TusInvalidHeaderError, FakeTusInvalidHeaderException)
    with pytest.raises(TusInvalidHeaderError) as caught:
        parse_upload_metadata("bad !!!")
    assert type(caught.value) is FakeTusInvalidHeaderException
    assert caught.value.details == {"header": "Upload-Metadata"}
    assert caught.value.status_code == 400


async def test_write_stream_uses_registered_payload_too_large(tmp_path: Path) -> None:
    register_error_class(PayloadTooLargeError, FakeFileTooLargeException)
    client = LocalObjectStorageClient(
        tmp_path, public_url="https://api.example.com", signing_secret="s"
    )

    async def chunks() -> AsyncIterator[bytes]:
        yield b"123456"

    with pytest.raises(PayloadTooLargeError) as caught:
        await client.write_stream("a.bin", chunks(), max_bytes=3)
    assert type(caught.value) is FakeFileTooLargeException
    assert caught.value.details == {"max_size_bytes": 3}
    assert caught.value.code == "FILE_TOO_LARGE"
