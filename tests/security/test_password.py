"""Tests for :mod:`tempest_common.security.password`.

Ported from ``tempest-fastapi-sdk``'s ``tests/utils/test_password.py``. The
FastAPI half (the ``422`` under ``register_exception_handlers``) and the runs
through ``UserAuthService`` stay there; here every generator assertion runs
the value through :func:`check_password_policy`, the rule the service applies.

Two halves. :class:`TestPasswordUtils` covers the bcrypt wrapper.
Everything below covers :func:`generate_password`, whose whole reason
to exist is that the obvious implementation — draw from one flat
alphabet, hope the character classes land — fails a quarter of the time
under a complexity policy.
"""

from __future__ import annotations

import secrets
import sys

import pytest

from tempest_common.errors import InvalidInputError, TempestError
from tempest_common.security import (
    DEFAULT_GENERATED_PASSWORD_LENGTH,
    PasswordPolicy,
    PasswordTooLongError,
    PasswordUtils,
    PasswordViolationCodeEnum,
    check_password_policy,
    generate_password,
)

bcrypt = pytest.importorskip("bcrypt")


class TestPasswordUtils:
    """Behavior of the bcrypt-backed :class:`PasswordUtils` helper."""

    def test_hash_returns_string(self) -> None:
        """Return a hashed string distinct from the plaintext input."""
        utils = PasswordUtils(rounds=4)
        result = utils.hash("hunter2")
        assert isinstance(result, str)
        assert result != "hunter2"

    def test_hash_is_non_deterministic(self) -> None:
        """Generate a fresh salt on every :meth:`PasswordUtils.hash` call."""
        utils = PasswordUtils(rounds=4)
        assert utils.hash("hunter2") != utils.hash("hunter2")

    def test_verify_accepts_correct_password(self) -> None:
        """Return ``True`` when the plaintext matches the stored hash."""
        utils = PasswordUtils(rounds=4)
        assert utils.verify("hunter2", utils.hash("hunter2")) is True

    def test_verify_rejects_wrong_password(self) -> None:
        """Return ``False`` when the plaintext does not match."""
        utils = PasswordUtils(rounds=4)
        assert utils.verify("wrong", utils.hash("hunter2")) is False

    def test_verify_handles_malformed_hash(self) -> None:
        """Return ``False`` rather than raising on garbage hash input."""
        assert PasswordUtils(rounds=4).verify("plain", "not-a-bcrypt-hash") is False

    def test_rounds_is_exposed(self) -> None:
        """Expose the configured cost factor on :attr:`PasswordUtils.rounds`."""
        assert PasswordUtils(rounds=6).rounds == 6

    def test_truncate_legacy_bcrypt_attribute_is_exposed(self) -> None:
        """Default ``truncate_legacy_bcrypt`` to ``True`` and honor overrides."""
        assert PasswordUtils(rounds=4).truncate_legacy_bcrypt is True
        assert (
            PasswordUtils(rounds=4, truncate_legacy_bcrypt=False).truncate_legacy_bcrypt
            is False
        )

    def test_verify_accepts_legacy_hash_for_password_over_72_bytes(self) -> None:
        """Verify an 80-byte password against a legacy 72-byte-truncated hash.

        Simulates a hash produced by ``passlib`` or ``bcrypt < 5``, which
        silently truncated inputs to 72 UTF-8 bytes before hashing. Under
        ``bcrypt >= 5.0.0``, calling ``bcrypt.checkpw`` directly with the
        80-byte password raises ``ValueError``.
        """
        utils = PasswordUtils(rounds=4)
        long_password = "a" * 72 + "EXTRA123"
        assert len(long_password.encode("utf-8")) == 80
        legacy_hash = bcrypt.hashpw(
            long_password.encode("utf-8")[:72], bcrypt.gensalt(rounds=4)
        ).decode("utf-8")
        with pytest.raises(ValueError, match="72 bytes"):
            bcrypt.checkpw(long_password.encode("utf-8"), legacy_hash.encode("utf-8"))
        assert utils.verify(long_password, legacy_hash) is True

    def test_verify_rejects_wrong_password_over_72_bytes(self) -> None:
        """Reject an 80-byte password whose first 72 bytes do not match."""
        utils = PasswordUtils(rounds=4)
        long_password = "a" * 72 + "EXTRA123"
        legacy_hash = bcrypt.hashpw(
            long_password.encode("utf-8")[:72], bcrypt.gensalt(rounds=4)
        ).decode("utf-8")
        assert utils.verify("b" + "a" * 71 + "EXTRA123", legacy_hash) is False

    def test_verify_truncates_utf8_multibyte_at_byte_boundary(self) -> None:
        """Truncate in UTF-8 bytes so mid-character cuts match ``bcrypt < 5``."""
        utils = PasswordUtils(rounds=4)
        multibyte_password = "a" * 71 + "é" + "tail"
        raw_bytes = multibyte_password.encode("utf-8")
        assert len(raw_bytes) == 77
        legacy_hash = bcrypt.hashpw(raw_bytes[:72], bcrypt.gensalt(rounds=4)).decode(
            "utf-8"
        )
        assert utils.verify(multibyte_password, legacy_hash) is True
        assert utils.verify("b" + multibyte_password[1:], legacy_hash) is False

    def test_verify_rejects_over_72_bytes_when_legacy_truncation_disabled(
        self,
    ) -> None:
        """Return ``False`` past 72 bytes when ``truncate_legacy_bcrypt=False``."""
        utils = PasswordUtils(rounds=4, truncate_legacy_bcrypt=False)
        exact_72 = "a" * 72
        hashed = utils.hash(exact_72)
        assert utils.verify(exact_72, hashed) is True
        assert utils.verify(exact_72 + "EXTRA123", hashed) is False

    def test_hash_still_rejects_password_over_72_bytes(self) -> None:
        """Refuse inputs over 72 UTF-8 bytes with the framework-free 422."""
        utils = PasswordUtils(rounds=4, truncate_legacy_bcrypt=True)
        with pytest.raises(PasswordTooLongError) as info:
            utils.hash("a" * 80)
        assert type(info.value) is PasswordTooLongError
        assert isinstance(info.value, ValueError)
        assert isinstance(info.value, InvalidInputError)
        assert info.value.status_code == 422
        assert info.value.code == "VALIDATION_ERROR"
        assert info.value.message == "password must be at most 72 bytes"
        assert info.value.details == {"max_bytes": 72, "length_bytes": 80}

    def test_hash_measures_the_limit_in_bytes(self) -> None:
        """36 two-byte letters hash; 37 of them are 74 bytes and refuse."""
        utils = PasswordUtils(rounds=4)
        assert utils.verify("é" * 36, utils.hash("é" * 36))
        with pytest.raises(PasswordTooLongError) as info:
            utils.hash("é" * 37)
        assert info.value.details == {"max_bytes": 72, "length_bytes": 74}

    def test_dummy_verify_fails_at_the_instance_cost(self) -> None:
        """Spend one bcrypt check against a cached throwaway hash."""
        utils = PasswordUtils(rounds=5)
        assert utils.dummy_verify("hunter2") is False
        first = utils._dummy_hash
        assert first is not None
        assert first.startswith("$2b$05$")
        assert utils.dummy_verify("hunter2") is False
        assert utils._dummy_hash == first

    def test_dummy_verify_handles_password_over_72_bytes(self) -> None:
        """Return ``False`` cleanly when ``dummy_verify`` receives >72 bytes."""
        assert PasswordUtils(rounds=4).dummy_verify("a" * 80) is False

    async def test_async_variants_match_the_sync_ones(self) -> None:
        """The ``*_async`` methods run the same code off the event loop."""
        utils = PasswordUtils(rounds=4)
        hashed = await utils.hash_async("hunter2")
        assert await utils.verify_async("hunter2", hashed) is True
        assert await utils.verify_async("wrong", hashed) is False
        assert await utils.dummy_verify_async("hunter2") is False
        with pytest.raises(PasswordTooLongError):
            await utils.hash_async("a" * 73)


class TestMissingBcrypt:
    """Without the ``[password]`` extra the module imports and says why."""

    def test_missing_bcrypt_names_both_extras(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "bcrypt", None)
        with pytest.raises(ImportError, match=r"tempest-common\[password\]") as info:
            PasswordUtils()
        assert "tempest-fastapi-sdk[auth]" in str(info.value)


class TestCheckPasswordPolicy:
    """The policy check returns the violation instead of raising."""

    def test_accepts_a_password_within_bounds(self) -> None:
        assert check_password_policy("longenough") is None

    def test_too_short(self) -> None:
        violation = check_password_policy("short", PasswordPolicy(min_length=8))
        assert violation is not None
        assert violation.code is PasswordViolationCodeEnum.PASSWORD_TOO_SHORT
        assert violation.details == {"min_length": 8}

    def test_complexity_raises_the_floor_to_eight(self) -> None:
        violation = check_password_policy(
            "Aa1!", PasswordPolicy(min_length=4, require_complexity=True)
        )
        assert violation is not None
        assert violation.details == {"min_length": 8}

    def test_too_long_counts_bytes(self) -> None:
        violation = check_password_policy("é" * 37)
        assert violation is not None
        assert violation.code is PasswordViolationCodeEnum.PASSWORD_TOO_LONG
        assert violation.details == {"max_bytes": 72, "length_bytes": 74}

    def test_too_weak_lists_the_missing_classes(self) -> None:
        violation = check_password_policy(
            "alllowercase", PasswordPolicy(require_complexity=True)
        )
        assert violation is not None
        assert violation.code is PasswordViolationCodeEnum.PASSWORD_TOO_WEAK
        assert violation.details == {
            "missing_classes": ["uppercase", "digit", "special"]
        }

    def test_from_settings_reads_the_three_fields(self) -> None:
        class Settings:
            AUTH_PASSWORD_MIN_LENGTH: int = 12
            AUTH_PASSWORD_MAX_BYTES: int = 64
            AUTH_PASSWORD_REQUIRE_COMPLEXITY: bool = True

        assert PasswordPolicy.from_settings(Settings()) == PasswordPolicy(
            min_length=12, max_bytes=64, require_complexity=True
        )


SAMPLES: int = 500
"""Draws per policy combination.

Enough that a generator failing even 1% of the time is caught with
probability above 99%, and small enough that the module stays fast.
"""


class TestGeneratedPasswordsSatisfyThePolicy:
    """The generator's output is accepted by the policy that produced it."""

    @pytest.mark.parametrize("complexity", [True, False])
    @pytest.mark.parametrize("min_length", [1, 8, 12, 20, 64, 72])
    def test_every_draw_is_accepted(self, complexity: bool, min_length: int) -> None:
        policy = PasswordPolicy(min_length=min_length, require_complexity=complexity)
        for _ in range(SAMPLES):
            password = generate_password(
                min_length=min_length, max_bytes=72, require_complexity=complexity
            )
            assert check_password_policy(password, policy) is None

    def test_length_respects_both_bounds(self) -> None:
        password = generate_password(min_length=40, max_bytes=48)
        assert 40 <= len(password) <= 48

    def test_defaults_to_the_declared_length(self) -> None:
        assert len(generate_password()) == DEFAULT_GENERATED_PASSWORD_LENGTH

    def test_ascii_only_so_length_equals_byte_count(self) -> None:
        for _ in range(SAMPLES):
            password = generate_password()
            assert len(password.encode("utf-8")) == len(password)

    def test_draws_differ(self) -> None:
        assert len({generate_password() for _ in range(SAMPLES)}) == SAMPLES

    def test_unsatisfiable_policy_is_refused_loudly(self) -> None:
        with pytest.raises(ValueError, match="unsatisfiable"):
            generate_password(min_length=32, max_bytes=16)

    def test_exclude_ambiguous_omits_confusable_characters(self) -> None:
        """``exclude_ambiguous=True`` omits ``I``, ``l``, ``1``, ``O`` and ``0``."""
        policy = PasswordPolicy(min_length=12, require_complexity=True)
        ambiguous = set("Il1O0")
        for _ in range(SAMPLES):
            password = generate_password(
                min_length=12, require_complexity=True, exclude_ambiguous=True
            )
            assert not (set(password) & ambiguous)
            assert check_password_policy(password, policy) is None


class TestTheDefectThisGuardExistsFor:
    """A flat-alphabet generator fails the same policy, often."""

    def test_token_urlsafe_is_rejected_by_the_complexity_policy(self) -> None:
        """``secrets.token_urlsafe`` is not a compliant password source."""
        policy = PasswordPolicy(require_complexity=True)
        rejected = sum(
            check_password_policy(secrets.token_urlsafe(32), policy) is not None
            for _ in range(SAMPLES)
        )
        assert rejected > 0

    def test_token_hex_never_satisfies_the_complexity_policy(self) -> None:
        """``token_hex`` has no uppercase and no special character."""
        policy = PasswordPolicy(require_complexity=True)
        for _ in range(50):
            assert check_password_policy(secrets.token_hex(32), policy) is not None


def test_the_error_is_a_tempest_error() -> None:
    assert issubclass(PasswordTooLongError, TempestError)
