"""Fixtures for the redaction tests."""

from collections.abc import Iterator
from typing import Any

import pytest
import sentry_sdk
from sentry_sdk.client import NonRecordingClient

from tempest_common.redaction import SENTRY_COMPONENT_TAG
from tests._logging_guard import restored_root_logging


@pytest.fixture(autouse=True)
def _restore_root_logging() -> Iterator[None]:
    """Undo whatever the test did to the root logger.

    Yields:
        None: Control to the test.
    """
    with restored_root_logging():
        yield


@pytest.fixture
def recorded_init(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    """Replace ``sentry_sdk.init`` with a recorder and clear the tag after.

    The process looks as if no client was built, whatever an earlier test left
    behind: on ``sentry-sdk`` 2.x a client without a DSN still counts as
    active.

    Yields:
        list[dict[str, Any]]: The keyword arguments of every ``init`` call.
    """
    calls: list[dict[str, Any]] = []

    def fake_init(**options: Any) -> None:
        """Record the options instead of building a client.

        Args:
            **options (Any): What ``init_sentry`` passed.
        """
        calls.append(options)

    monkeypatch.setattr(sentry_sdk, "init", fake_init)
    monkeypatch.setattr(sentry_sdk, "get_client", NonRecordingClient)
    yield calls
    sentry_sdk.Scope.get_global_scope().remove_tag(SENTRY_COMPONENT_TAG)
