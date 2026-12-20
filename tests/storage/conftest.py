"""Shared fixtures for storage tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tempest_common.errors import PayloadTooLargeError, register_error_class
from tempest_common.storage.errors import (
    IntegrationDisabledError,
    StorageError,
    StorageIntegrityError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
    TusInvalidHeaderError,
)


@pytest.fixture(autouse=True)
def _clean_error_registry() -> Iterator[None]:
    """Ensure every storage error registration is cleared after each test."""
    classes = (
        StorageError,
        StorageUnavailableError,
        StorageObjectNotFoundError,
        StorageIntegrityError,
        IntegrationDisabledError,
        TusInvalidHeaderError,
        PayloadTooLargeError,
    )
    previous = {cls: register_error_class(cls, None) for cls in classes}
    try:
        yield
    finally:
        for cls, old in previous.items():
            register_error_class(cls, old)
