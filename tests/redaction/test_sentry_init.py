"""Tests for :func:`tempest_common.redaction.init_sentry`.

The unit tests replace ``sentry_sdk.init`` with a recorder, so no client is
ever built in the test process. The end-to-end tests run a real
``sentry_sdk.init`` in a subprocess, with a transport that keeps the events
in memory: Sentry's integrations patch the logging module for the whole
process, and that must not leak into the rest of the suite. No test opens a
socket. The scenarios that need FastAPI, TaskIQ or the exception handlers live
in ``tempest-fastapi-sdk``.
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import logging
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import sentry_sdk
from sentry_sdk.consts import ClientConstructor
from sentry_sdk.integrations import DidNotEnable
from sentry_sdk.integrations.logging import LoggingIntegration

from tempest_common.redaction import (
    SENTRY_COMPONENT_TAG,
    SENTRY_INSTALL_HINT,
    RedactionPolicy,
    SentryComponentEnum,
    init_sentry,
)
from tests.redaction._sentry_settings import Settings

DSN: str = "https://public@127.0.0.1:9/1"


ROOT: Path = Path(__file__).resolve().parents[2]
"""The repository root, from where the subprocesses import ``tests``."""


class TestNoOp:
    """An empty DSN leaves Sentry off."""

    def test_empty_dsn_returns_false_without_init(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """No DSN: ``False``, and ``sentry_sdk.init`` is never called."""
        assert init_sentry(Settings(), component="worker") is False
        assert recorded_init == []

    def test_empty_dsn_does_not_need_sentry_sdk(self) -> None:
        """No DSN works with ``sentry-sdk`` uninstalled, and never imports it."""
        script = textwrap.dedent(
            """
            import sys

            class Block:
                def find_spec(self, name, path=None, target=None):
                    if name == "sentry_sdk" or name.startswith("sentry_sdk."):
                        raise ImportError("blocked")
                    return None

            sys.meta_path.insert(0, Block())
            from tempest_common.redaction import init_sentry
            from tests.redaction._sentry_settings import Settings

            print(init_sentry(Settings(), component="worker"))
            print("sentry_sdk" in sys.modules)
            """
        )
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "SENTRY_DSN": ""},
        )

        assert result.stdout.split() == ["False", "False"]

    def test_dsn_without_sentry_sdk_names_the_extra(self) -> None:
        """A DSN with ``sentry-sdk`` missing raises the install hint."""
        script = textwrap.dedent(
            f"""
            import sys

            class Block:
                def find_spec(self, name, path=None, target=None):
                    if name == "sentry_sdk" or name.startswith("sentry_sdk."):
                        raise ImportError("blocked")
                    return None

            sys.meta_path.insert(0, Block())
            from tempest_common.redaction import init_sentry
            from tests.redaction._sentry_settings import Settings

            try:
                init_sentry(
                    Settings(SENTRY_DSN={DSN!r}),
                    component="worker",
                )
            except ImportError as exc:
                print(exc)
            """
        )
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )

        assert result.stdout.strip() == SENTRY_INSTALL_HINT
        assert "[sentry]" in SENTRY_INSTALL_HINT


class TestOptions:
    """What reaches ``sentry_sdk.init``."""

    def test_maps_every_setting(self, recorded_init: list[dict[str, Any]]) -> None:
        """DSN, environment and traces rate come from the settings."""
        settings = Settings(
            SENTRY_DSN=DSN,
            SENTRY_ENVIRONMENT="staging",
            SENTRY_TRACES_SAMPLE_RATE=0.25,
        )

        assert init_sentry(settings, component="worker") is True

        (options,) = recorded_init
        assert options["dsn"] == DSN
        assert options["environment"] == "staging"
        assert options["traces_sample_rate"] == 0.25

    def test_unset_values_are_not_passed(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """Empty environment and unset rates leave ``sentry-sdk``'s defaults."""
        init_sentry(Settings(SENTRY_DSN=DSN), component="worker")

        (options,) = recorded_init
        for absent in (
            "environment",
            "traces_sample_rate",
            "profiles_sample_rate",
            "profile_session_sample_rate",
        ):
            assert absent not in options

    def test_profiles_rate_uses_the_option_the_installed_sdk_has(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """2.x takes ``profiles_sample_rate``; 3.x the session rate."""
        init_sentry(
            Settings(SENTRY_DSN=DSN, SENTRY_PROFILES_SAMPLE_RATE=0.5),
            component="worker",
        )

        (options,) = recorded_init
        major = int(sentry_sdk.VERSION.split(".")[0])
        if major >= 3:
            assert options["profile_session_sample_rate"] == 0.5
            assert options["profile_lifecycle"] == "trace"
            assert "profiles_sample_rate" not in options
        else:
            assert options["profiles_sample_rate"] == 0.5

    def test_before_send_redacts_by_default(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """The SDK's redacting ``before_send`` is installed."""
        init_sentry(Settings(SENTRY_DSN=DSN), component="worker")

        before_send = recorded_init[0]["before_send"]
        event: dict[str, object] = {"message": "Bearer abc123"}
        assert before_send(event, {}) == {"message": "[Filtered]"}

    def test_policy_replaces_the_default(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """A ``policy`` reaches the ``before_send``."""
        policy = RedactionPolicy(extra_keys={"cpf"}, replacement="<x>")
        init_sentry(Settings(SENTRY_DSN=DSN), component="worker", policy=policy)

        before_send = recorded_init[0]["before_send"]
        event: dict[str, object] = {"cpf": "123"}
        assert before_send(event, {}) == {"cpf": "<x>"}

    def test_extra_options_are_forwarded_and_win(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """``**options`` reach ``init`` and override the computed ones."""
        init_sentry(
            Settings(SENTRY_DSN=DSN, SENTRY_ENVIRONMENT="staging"),
            component="worker",
            release="svc@1.2.3",
            environment="override",
        )

        (options,) = recorded_init
        assert options["release"] == "svc@1.2.3"
        assert options["environment"] == "override"

    def test_component_becomes_a_global_tag(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """The component value is set as a tag on the global scope."""
        init_sentry(Settings(SENTRY_DSN=DSN), component=SentryComponentEnum.WORKER)

        tags = sentry_sdk.Scope.get_global_scope()._tags
        assert tags[SENTRY_COMPONENT_TAG] == "worker"

    def test_unknown_component_is_refused(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """A typo raises instead of falling into a default integration set."""
        with pytest.raises(ValueError, match="wroker"):
            init_sentry(Settings(SENTRY_DSN=DSN), component="wroker")  # type: ignore[arg-type]
        assert recorded_init == []


class TestIntegrations:
    """The integrations each component enables."""

    def test_api_gets_logging_starlette_and_fastapi(
        self,
        recorded_init: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The API process adds the two web integrations to logging."""

        class StarletteIntegration:
            """Stands in for the one that needs Starlette installed."""

        class FastApiIntegration:
            """Stands in for the one that needs FastAPI installed."""

        for integration in (StarletteIntegration, FastApiIntegration):
            name = integration.__name__.removesuffix("Integration").lower()
            module = ModuleType(name)
            setattr(module, integration.__name__, integration)
            monkeypatch.setitem(sys.modules, f"sentry_sdk.integrations.{name}", module)
        init_sentry(Settings(SENTRY_DSN=DSN), component="api")

        kinds = [type(i) for i in recorded_init[0]["integrations"]]
        assert kinds == [LoggingIntegration, StarletteIntegration, FastApiIntegration]

    @pytest.mark.skipif(
        importlib.util.find_spec("starlette") is not None,
        reason="starlette is installed",
    )
    def test_api_without_the_framework_is_refused(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """``sentry-sdk`` says what is missing, and Sentry stays off."""
        with pytest.raises(DidNotEnable):
            init_sentry(Settings(SENTRY_DSN=DSN), component="api")
        assert recorded_init == []

    def test_worker_gets_logging_only(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """A worker relies on the logging integration alone."""
        init_sentry(Settings(SENTRY_DSN=DSN), component="worker")

        kinds = [type(i) for i in recorded_init[0]["integrations"]]
        assert kinds == [LoggingIntegration]

    def test_logged_errors_become_events_and_nothing_ships_as_logs(
        self, recorded_init: list[dict[str, Any]]
    ) -> None:
        """``ERROR`` records become events; none goes to Sentry Logs."""
        init_sentry(Settings(SENTRY_DSN=DSN), component="worker")

        (integration,) = recorded_init[0]["integrations"]
        handlers = vars(integration)
        event_handler = handlers.get("_event_handler", handlers.get("_handler"))
        assert event_handler is not None
        assert event_handler.level == logging.ERROR
        assert handlers.get("_logs_handler") is None


SCRIPT_PRELUDE: str = textwrap.dedent(
    """
    import asyncio
    import json

    import sentry_sdk
    from sentry_sdk.transport import Transport

    from tempest_common.redaction import init_sentry
    from tests.redaction._sentry_settings import Settings

    events = []


    class Memory(Transport):
        def capture_envelope(self, envelope):
            for item in envelope.items:
                if item.type == "event":
                    events.append(item.payload.json)


    settings = Settings(
        SENTRY_DSN="https://public@127.0.0.1:9/1",
        SENTRY_ENVIRONMENT="staging",
    )


    def report(**extra):
        sentry_sdk.flush()
        print(json.dumps({
            "events": [
                {
                    "tags": event.get("tags"),
                    "environment": event.get("environment"),
                    "logger": event.get("logger"),
                    "text": json.dumps(event),
                }
                for event in events
            ],
            **extra,
        }))
    """
)


def _run(body: str) -> dict[str, Any]:
    """Run ``SCRIPT_PRELUDE`` plus ``body`` in a fresh interpreter.

    Args:
        body (str): The scenario.

    Returns:
        dict[str, Any]: The JSON the scenario printed on its last line.
    """
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT_PRELUDE + textwrap.dedent(body)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "SENTRY_AGENT_HINTS": "0"},
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    report: dict[str, Any] = json.loads(result.stdout.strip().splitlines()[-1])
    return report


class TestEndToEnd:
    """A real ``sentry_sdk.init`` in a subprocess, events kept in memory."""

    def test_a_logged_failure_reaches_sentry_redacted(self) -> None:
        """An ``ERROR`` record with a traceback is one tagged event."""
        report = _run(
            """
            import logging

            first = init_sentry(settings, component="worker", transport=Memory)
            try:
                raise RuntimeError("upstream refused sk_live_abcdefghijklmnop")
            except RuntimeError:
                logging.getLogger("worker").exception("task failed")
            report(first=first)
            """
        )

        assert report["first"] is True
        (event,) = report["events"]
        assert event["tags"] == {"component": "worker"}
        assert event["environment"] == "staging"
        assert event["logger"] == "worker"
        assert "task failed" in event["text"]
        assert "sk_live_abcdefghijklmnop" not in event["text"]

    def test_second_call_keeps_the_first_client(self) -> None:
        """Calling twice does not build a second client nor retag."""
        report = _run(
            """
            first = init_sentry(settings, component="worker", transport=Memory)
            client = sentry_sdk.get_client()
            second = init_sentry(settings, component="api", transport=Memory)
            sentry_sdk.capture_message("hello")
            report(
                first=first,
                second=second,
                same_client=sentry_sdk.get_client() is client,
            )
            """
        )

        assert report["first"] is True
        assert report["second"] is False
        assert report["same_client"] is True
        (event,) = report["events"]
        assert event["tags"] == {"component": "worker"}

    def test_existing_client_is_left_alone(self) -> None:
        """A client built by a direct ``sentry_sdk.init`` is kept."""
        report = _run(
            """
            sentry_sdk.init(
                dsn="https://other@127.0.0.1:9/2", transport=Memory
            )
            returned = init_sentry(settings, component="worker", transport=Memory)
            report(returned=returned, dsn=str(sentry_sdk.get_client().dsn))
            """
        )

        assert report["returned"] is False
        assert report["dsn"] == "https://other@127.0.0.1:9/2"

    def test_plain_init_on_3x_misses_what_init_sentry_reports(self) -> None:
        """The control: a bare ``sentry_sdk.init`` on 3.x drops a logged error.

        ``sentry-sdk`` 3.x no longer turns a logged ``ERROR`` into an event, so
        a failure a task runner logs never reaches Sentry without
        :func:`init_sentry`'s logging integration. On 2.x the default logging
        integration still reports it.
        """
        report = _run(
            """
            import logging

            sentry_sdk.init(dsn="https://public@127.0.0.1:9/1", transport=Memory)
            logging.getLogger("worker").error("task failed")
            report()
            """
        )

        major = int(sentry_sdk.VERSION.split(".")[0])
        assert len(report["events"]) == (0 if major >= 3 else 1)


def _structured_logs_script(*, structured_logs: bool) -> str:
    """Build a script that counts the Sentry Logs one process ships.

    Args:
        structured_logs (bool): Passed to :func:`init_sentry`.

    Returns:
        str: A script printing the JSON list of shipped log bodies.
    """
    return textwrap.dedent(
        f"""
        import json, logging
        import sentry_sdk
        from sentry_sdk.transport import Transport

        from tempest_common.redaction import init_sentry
        from tests.redaction._sentry_settings import Settings

        bodies = []

        class Memory(Transport):
            def capture_envelope(self, envelope):
                for item in envelope.items:
                    if item.type == "log":
                        for log in item.payload.json["items"]:
                            bodies.append(log["body"])

        init_sentry(
            Settings(SENTRY_DSN="{DSN}"),
            component="worker",
            structured_logs={structured_logs},
            transport=Memory,
            default_integrations=False,
        )
        logging.getLogger().setLevel(logging.INFO)
        logging.getLogger("app").info("from stdlib")
        logging.getLogger("app").error("stdlib error")
        sentry_sdk.logger.info("structured token=abc123")
        sentry_sdk.flush()
        print(json.dumps(bodies))
        """
    )


@pytest.mark.parametrize("structured_logs", [True, False])
def test_structured_logs_ship_only_the_sentry_logger(structured_logs: bool) -> None:
    """``sentry_sdk.logger`` ships redacted; the stdlib never does (#1138).

    Only 2.x has a switch: 3.x ships ``sentry_sdk.logger`` with either value.
    """
    has_switch = (
        "enable_logs" in inspect.signature(ClientConstructor.__init__).parameters
    )
    expected: list[str] = (
        [] if has_switch and not structured_logs else ["structured token=[Filtered]"]
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            _structured_logs_script(structured_logs=structured_logs),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout.strip().splitlines()[-1]) == expected
