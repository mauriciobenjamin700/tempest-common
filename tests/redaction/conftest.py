"""Fixtures for the redaction tests."""

from collections.abc import Iterator

import pytest

from tests._logging_guard import restored_root_logging


@pytest.fixture(autouse=True)
def _restore_root_logging() -> Iterator[None]:
    """Undo whatever the test did to the root logger.

    Yields:
        None: Control to the test.
    """
    with restored_root_logging():
        yield
