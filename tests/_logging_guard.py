"""Undo the root-logger changes a logging test leaves behind.

Ported from tempest-fastapi-sdk's ``tests/_logging_guard.py`` (#1020 there).
:func:`tempest_common.logging.configure_root_once` and
:class:`tempest_common.logging.LogUtils` attach handlers to the **root**
logger and set the process-wide configure-once latch; a handler left on root
by one test writes into the next test's captured streams.

pytest adds and removes its own capture handlers on root around every
phase, so this does not put the handler list back as it was — that would
resurrect the setup phase's capture handler. It restores the level, the
``disabled`` flag and ``propagate``, removes and closes every non-pytest
handler the test added, and puts back the latch
(``tempest_common.logging.config._root_configured``). Without the latch, a
test that relied on ``LogUtils`` configuring root found it already ``True``
from an earlier test whose handlers this had just removed, and logged into a
root at ``WARNING`` with nothing attached.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator

from tempest_common.logging import config as logging_config

PYTEST_LOGGING_MODULE: str = "_pytest.logging"
"""Where the handlers pytest installs on root around each phase live."""


def _is_pytest_handler(handler: logging.Handler) -> bool:
    """Tell whether ``handler`` is one pytest manages itself.

    Args:
        handler (logging.Handler): A handler attached to the root logger.

    Returns:
        bool: ``True`` for pytest's capture and live-logging handlers.
    """
    return type(handler).__module__ == PYTEST_LOGGING_MODULE


@contextlib.contextmanager
def restored_root_logging() -> Iterator[None]:
    """Put the root logger back the way the block found it.

    Yields:
        None: Control to the block.
    """
    root = logging.getLogger()
    level = root.level
    disabled = root.disabled
    propagate = root.propagate
    before = set(root.handlers)
    latch = logging_config._root_configured
    try:
        yield
    finally:
        for handler in list(root.handlers):
            if handler in before or _is_pytest_handler(handler):
                continue
            root.removeHandler(handler)
            with contextlib.suppress(Exception):
                handler.close()
        root.setLevel(level)
        root.disabled = disabled
        root.propagate = propagate
        logging_config._root_configured = latch
