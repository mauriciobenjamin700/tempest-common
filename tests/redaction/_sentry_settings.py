"""Settings for the Sentry tests, also imported by their subprocesses."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """The shape of ``tempest-fastapi-sdk``'s ``SentrySettings``."""

    SENTRY_DSN: str = ""
    SENTRY_ENVIRONMENT: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float | None = None
    SENTRY_PROFILES_SAMPLE_RATE: float | None = None

    @property
    def sentry_configured(self) -> bool:
        """Whether a DSN is set.

        Returns:
            bool: ``True`` when ``SENTRY_DSN`` is not empty.
        """
        return bool(self.SENTRY_DSN)
