"""Tests for ``tempest_common.lifecycle.ModelLifecycle``.

The SDK exercises the lifecycle through every genai loader; these tests pin
the contract on a bare owner, so the package carries its own proof.
"""

from __future__ import annotations

import threading
import time

from tempest_common.lifecycle import ModelLifecycle


class _Owner:
    """A fake model owner that counts builds and releases."""

    def __init__(self, build_seconds: float = 0.0) -> None:
        """Create the owner.

        Args:
            build_seconds (float): How long a build sleeps, to widen races.
        """
        self.model: object | None = None
        self.builds: int = 0
        self.releases: int = 0
        self._build_seconds: float = build_seconds
        self.lifecycle: ModelLifecycle = ModelLifecycle(
            build=self._build,
            release=self._release,
            is_loaded=lambda: self.model is not None,
        )

    def _build(self) -> None:
        """Build the fake model."""
        time.sleep(self._build_seconds)
        self.builds += 1
        self.model = object()

    def _release(self) -> None:
        """Drop the fake model."""
        self.releases += 1
        self.model = None


class TestLoad:
    def test_use_builds_once(self) -> None:
        owner = _Owner()
        with owner.lifecycle.use():
            assert owner.model is not None
        with owner.lifecycle.use():
            pass
        assert owner.builds == 1

    def test_concurrent_cold_start_builds_once(self) -> None:
        owner = _Owner(build_seconds=0.05)
        start = threading.Barrier(8)

        def call() -> None:
            start.wait()
            with owner.lifecycle.use():
                pass

        threads = [threading.Thread(target=call) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        assert owner.builds == 1

    def test_load_counts_nothing_afterwards(self) -> None:
        owner = _Owner()
        owner.lifecycle.load()
        assert owner.lifecycle.in_flight == 0
        assert owner.model is not None


class TestUnload:
    def test_unload_releases_an_idle_model(self) -> None:
        owner = _Owner()
        owner.lifecycle.load()
        assert owner.lifecycle.unload() is True
        assert owner.model is None

    def test_unload_of_an_unloaded_model_is_false(self) -> None:
        assert _Owner().lifecycle.unload() is False

    def test_unload_during_a_call_is_deferred_to_its_end(self) -> None:
        owner = _Owner()
        with owner.lifecycle.use():
            assert owner.lifecycle.unload() is False
            assert owner.lifecycle.unload_pending is True
            assert owner.model is not None
        assert owner.model is None
        assert owner.releases == 1

    def test_unload_if_idle_refuses_a_call_in_flight(self) -> None:
        owner = _Owner()
        with owner.lifecycle.use():
            assert owner.lifecycle.unload_if_idle(0.0) is False
        assert owner.model is not None

    def test_unload_if_idle_respects_the_threshold(self) -> None:
        owner = _Owner()
        owner.lifecycle.load()
        assert owner.lifecycle.unload_if_idle(3600.0) is False
        assert owner.lifecycle.unload_if_idle(None) is False
        owner.lifecycle.last_used -= 10.0
        assert owner.lifecycle.unload_if_idle(5.0) is True
        assert owner.model is None


class TestEviction:
    def test_an_evicted_model_is_readmitted_before_it_builds(self) -> None:
        owner = _Owner()
        readmitted: list[bool] = []
        owner.lifecycle.load()
        owner.lifecycle.unload()

        def readmit() -> None:
            readmitted.append(True)
            owner.lifecycle.clear_eviction()

        owner.lifecycle.mark_evicted(readmit)
        assert owner.lifecycle.evicted is True
        with owner.lifecycle.use():
            pass
        assert readmitted == [True]
        assert owner.lifecycle.evicted is False
