"""Password hashing, policy check and generation.

:class:`PasswordUtils` hashes with bcrypt and needs the ``[password]``
extra (``tempest-fastapi-sdk[auth]`` brings it too). ``bcrypt`` is imported
inside the methods, so ``import tempest_common.security`` keeps working
without it -- the class raises :class:`ImportError` on instantiation
instead. :class:`PasswordPolicy`, :func:`check_password_policy` and
:func:`generate_password` need only the standard library.

Copied from ``tempest_fastapi_sdk.utils.password`` (1.3.3) with the same
public names; the refusal over 72 bytes is
:class:`~tempest_common.security.PasswordTooLongError`, built through
:func:`tempest_common.errors.make_error`.
"""

from __future__ import annotations

import asyncio
import secrets
import string
from dataclasses import dataclass
from typing import Any, Final, Protocol

from tempest_common.enums import BaseStrEnum
from tempest_common.errors.factories import make_error
from tempest_common.security.errors import PasswordTooLongError

_BCRYPT_MAX_BYTES: int = 72
"""Maximum password length in UTF-8 bytes accepted by bcrypt."""

_MISSING_BCRYPT_MESSAGE: Final[str] = (
    "PasswordUtils requires bcrypt: install tempest-common[password] "
    "(tempest-fastapi-sdk[auth] brings it too)."
)
"""``ImportError`` message raised when ``bcrypt`` is not installed.

It names both extras that carry ``bcrypt``: ``tempest-common[password]``
and ``tempest-fastapi-sdk[auth]``, which re-exports these same objects.
"""


class PasswordSettingsLike(Protocol):
    """The three settings fields :meth:`PasswordPolicy.from_settings` reads.

    Declared as read-only properties so frozen settings classes (such as
    ``tempest-fastapi-sdk``'s ``AuthSettings``) and plain objects with
    ordinary attributes are both accepted.
    """

    @property
    def AUTH_PASSWORD_MIN_LENGTH(self) -> int:  # noqa: N802
        """Return the minimum password length in characters."""
        ...

    @property
    def AUTH_PASSWORD_MAX_BYTES(self) -> int:  # noqa: N802
        """Return the maximum password length in UTF-8 bytes."""
        ...

    @property
    def AUTH_PASSWORD_REQUIRE_COMPLEXITY(self) -> bool:  # noqa: N802
        """Return whether character-class complexity is required."""
        ...


@dataclass(frozen=True)
class PasswordPolicy:
    """The length + complexity rules a plaintext password must satisfy.

    The same three numbers ``tempest-fastapi-sdk``'s ``AuthSettings`` declares
    (``AUTH_PASSWORD_MIN_LENGTH``, ``AUTH_PASSWORD_MAX_BYTES``,
    ``AUTH_PASSWORD_REQUIRE_COMPLEXITY``), in a value object any caller
    can build — so a surface that takes a password but has no settings
    object of its own (the admin panel's password field) enforces the
    project's real rules instead of inventing its own.

    Build it from your settings with :meth:`from_settings`; the defaults
    here mirror the ``AuthSettings`` field defaults.

    Attributes:
        min_length (int): Minimum length in characters.
        max_bytes (int): Maximum length in UTF-8 **bytes** — the unit
            bcrypt counts.
        require_complexity (bool): Require one lowercase, one uppercase,
            one digit and one non-alphanumeric character, and raise the
            effective length floor to at least 8.
    """

    min_length: int = 8
    max_bytes: int = 72
    require_complexity: bool = False

    @classmethod
    def from_settings(cls, settings: PasswordSettingsLike) -> PasswordPolicy:
        """Read the policy off an ``AuthSettings``-shaped object.

        Args:
            settings (PasswordSettingsLike): Any object carrying the three
                ``AUTH_PASSWORD_*`` attributes — typically the service's
                own ``Settings`` composed from ``AuthSettings``.

        Returns:
            PasswordPolicy: The policy those settings describe.
        """
        return cls(
            min_length=int(settings.AUTH_PASSWORD_MIN_LENGTH),
            max_bytes=int(settings.AUTH_PASSWORD_MAX_BYTES),
            require_complexity=bool(settings.AUTH_PASSWORD_REQUIRE_COMPLEXITY),
        )


class PasswordViolationCodeEnum(BaseStrEnum):
    """Which rule of a :class:`PasswordPolicy` a password broke.

    Stable identifiers a client can branch on and a message catalog can
    translate: ``tempest-fastapi-sdk``'s ``UserAuthService`` raises with
    the value as ``message_key``.

    Attributes:
        PASSWORD_TOO_SHORT: Below the effective minimum length.
        PASSWORD_TOO_LONG: Above ``max_bytes`` UTF-8 bytes (bcrypt's
            limit).
        PASSWORD_TOO_WEAK: Missing a required character class under
            complexity mode.
    """

    PASSWORD_TOO_SHORT = "PASSWORD_TOO_SHORT"
    PASSWORD_TOO_LONG = "PASSWORD_TOO_LONG"
    PASSWORD_TOO_WEAK = "PASSWORD_TOO_WEAK"


@dataclass(frozen=True)
class PasswordPolicyViolation:
    """Why a password was rejected, in a form both callers can render.

    Attributes:
        message (str): Human-readable reason.
        details (dict[str, Any]): Structured context — the bound that
            was crossed, or the character classes that were missing.
        code (PasswordViolationCodeEnum): Which rule was broken, stable
            across releases and locales.
    """

    message: str
    details: dict[str, Any]
    code: PasswordViolationCodeEnum


def check_password_policy(
    password: str,
    policy: PasswordPolicy | None = None,
) -> PasswordPolicyViolation | None:
    """Check a plaintext password against a policy.

    Returns the violation instead of raising, so a form can put the
    message next to the field while a service turns the same value into
    a validation error. That split is the reason this is a function and
    not part of an auth service: when the rule was private to one, every
    other surface that accepts a password — an admin form, a provisioning
    script — either skipped it or wrote its own.

    Args:
        password (str): The plaintext to check.
        policy (PasswordPolicy | None): The rules to apply. ``None``
            uses the ``AuthSettings`` defaults.

    Returns:
        PasswordPolicyViolation | None: The first violation found, or
        ``None`` when the password is acceptable.
    """
    policy = policy or PasswordPolicy()
    floor = policy.min_length
    if policy.require_complexity:
        floor = max(floor, 8)
    if len(password) < floor:
        return PasswordPolicyViolation(
            message=f"password must be at least {floor} characters",
            details={"min_length": floor},
            code=PasswordViolationCodeEnum.PASSWORD_TOO_SHORT,
        )
    encoded_length = len(password.encode("utf-8"))
    if encoded_length > policy.max_bytes:
        return PasswordPolicyViolation(
            message=f"password must be at most {policy.max_bytes} bytes",
            details={
                "max_bytes": policy.max_bytes,
                "length_bytes": encoded_length,
            },
            code=PasswordViolationCodeEnum.PASSWORD_TOO_LONG,
        )
    if not policy.require_complexity:
        return None
    missing: list[str] = []
    if not any(c.islower() for c in password):
        missing.append("lowercase")
    if not any(c.isupper() for c in password):
        missing.append("uppercase")
    if not any(c.isdigit() for c in password):
        missing.append("digit")
    if not any(not c.isalnum() for c in password):
        missing.append("special")
    if missing:
        return PasswordPolicyViolation(
            message=(
                "password must contain at least one "
                + ", ".join(missing)
                + " character"
            ),
            details={"missing_classes": missing},
            code=PasswordViolationCodeEnum.PASSWORD_TOO_WEAK,
        )
    return None


class PasswordUtils:
    """Hash and verify passwords using bcrypt.

    Stateless utility — instantiate once and reuse across the
    application. The cost factor (``rounds``) controls how slow
    hashing is; 12 is a sensible 2026 default. Raise it when CPU
    budget allows to keep up with hardware.

    Attributes:
        rounds (int): The bcrypt cost factor.
        truncate_legacy_bcrypt (bool): Whether :meth:`verify` truncates
            UTF-8 password bytes to 72 bytes before calling
            ``bcrypt.checkpw`` so legacy hashes created under ``passlib``
            or ``bcrypt < 5`` keep verifying on ``bcrypt >= 5.0.0``.
    """

    def __init__(
        self,
        *,
        rounds: int = 12,
        truncate_legacy_bcrypt: bool = True,
    ) -> None:
        """Initialize.

        Args:
            rounds (int): The bcrypt cost factor. Higher values make
                hashing slower and brute-force attacks harder.
                Defaults to ``12``.
            truncate_legacy_bcrypt (bool): Truncate ``plain`` to the
                first 72 UTF-8 bytes during :meth:`verify` so hashes
                produced by ``passlib`` or ``bcrypt < 5`` from passwords
                longer than 72 bytes continue to verify under
                ``bcrypt >= 5.0.0``. Set to ``False`` on greenfield
                services with no legacy hashes to reject any attempt
                over 72 bytes. Does not affect :meth:`hash`, which
                always refuses inputs over 72 bytes. Defaults to
                ``True``.

        Raises:
            ImportError: When ``bcrypt`` is not installed (the
                ``[password]`` extra).
        """
        try:
            import bcrypt  # noqa: F401
        except ImportError as exc:
            raise ImportError(_MISSING_BCRYPT_MESSAGE) from exc
        self.rounds: int = rounds
        self.truncate_legacy_bcrypt: bool = truncate_legacy_bcrypt
        self._dummy_hash: str | None = None

    def hash(self, plain: str) -> str:
        """Hash a plaintext password.

        bcrypt refuses inputs over **72 UTF-8 bytes** — note bytes, not
        characters, so an emoji costs four and an accented Latin letter
        two. The length is checked here, before bcrypt sees the input,
        and a longer password raises
        :class:`~tempest_common.security.PasswordTooLongError` (built
        through :func:`~tempest_common.errors.make_error`, so a web layer's
        registered subclass answers its ``422``), with ``max_bytes`` and
        ``length_bytes`` in ``details``. The error also subclasses
        :class:`ValueError`, the type bcrypt raises, so an existing
        ``except ValueError`` keeps catching it. This method never
        truncates, even when :attr:`truncate_legacy_bcrypt` is ``True``.

        Args:
            plain (str): The plaintext password.

        Returns:
            str: The bcrypt hash encoded as a UTF-8 string, ready to
            persist in a database column.

        Raises:
            PasswordTooLongError: When ``plain`` exceeds 72 UTF-8 bytes.
        """
        import bcrypt

        encoded = plain.encode("utf-8")
        if len(encoded) > _BCRYPT_MAX_BYTES:
            raise make_error(
                PasswordTooLongError,
                f"password must be at most {_BCRYPT_MAX_BYTES} bytes",
                details={
                    "max_bytes": _BCRYPT_MAX_BYTES,
                    "length_bytes": len(encoded),
                },
            )
        salt = bcrypt.gensalt(rounds=self.rounds)
        return bcrypt.hashpw(encoded, salt).decode("utf-8")

    def verify(self, plain: str, hashed: str) -> bool:
        """Verify a plaintext password against an existing hash.

        Catches malformed hashes and returns ``False`` rather than
        raising, so callers can branch on the boolean without
        bcrypt-specific error handling.

        When :attr:`truncate_legacy_bcrypt` is ``True`` (the default),
        ``plain`` is UTF-8 encoded and truncated to the first 72 bytes
        before calling ``bcrypt.checkpw``. Versions of ``bcrypt`` prior
        to 5.0 (and ``passlib``) truncated inputs silently at 72 bytes;
        starting with ``bcrypt 5.0.0``, both ``hashpw`` and ``checkpw``
        raise ``ValueError`` past 72 bytes instead. Truncating on
        verification keeps legacy hashes from long passphrases working
        without weakening them, because bcrypt never mixed bytes beyond
        the 72nd into the stored hash. :meth:`hash` never truncates.

        Args:
            plain (str): The plaintext password to verify.
            hashed (str): The previously stored bcrypt hash.

        Returns:
            bool: ``True`` if the password matches.
        """
        import bcrypt

        plain_bytes = plain.encode("utf-8")
        if self.truncate_legacy_bcrypt:
            plain_bytes = plain_bytes[:_BCRYPT_MAX_BYTES]
        try:
            return bool(
                bcrypt.checkpw(
                    plain_bytes,
                    hashed.encode("utf-8"),
                )
            )
        except (ValueError, TypeError):
            return False

    def dummy_verify(self, plain: str) -> bool:
        """Spend one :meth:`verify` against a throwaway hash, and fail.

        Call it on the login branch where no stored hash exists (unknown
        account), so that branch pays the same bcrypt cost as a wrong
        password. Without it the refusal for a missing account returns
        before any hashing, and the response time alone tells a caller
        which addresses are registered.

        The throwaway hash is built on first use with this instance's
        :attr:`rounds`, the cost the instance writes for real accounts,
        then cached; that first call pays one extra hash.

        Args:
            plain (str): The submitted plaintext password.

        Returns:
            bool: Always ``False``, so the call can stand where a
            :meth:`verify` result is expected.
        """
        if self._dummy_hash is None:
            self._dummy_hash = self.hash(secrets.token_urlsafe(16))
        self.verify(plain, self._dummy_hash)
        return False

    async def hash_async(self, plain: str) -> str:
        """Run :meth:`hash` in a worker thread, off the event loop.

        bcrypt is pure CPU: at ``rounds=12`` one call keeps the thread
        busy for a large fraction of a second, and calling :meth:`hash`
        straight from a coroutine stalls every other request on that
        worker for the whole time. ``bcrypt`` releases the GIL while it
        hashes, so moving the call to :func:`asyncio.to_thread` lets the
        loop keep serving and lets several hashes run in parallel on the
        default executor.

        Args:
            plain (str): The plaintext password.

        Returns:
            str: The bcrypt hash, exactly as :meth:`hash` returns it.

        Raises:
            PasswordTooLongError: When ``plain`` exceeds 72 UTF-8 bytes,
                raised from the worker thread exactly as :meth:`hash`
                raises it.
        """
        return await asyncio.to_thread(self.hash, plain)

    async def verify_async(self, plain: str, hashed: str) -> bool:
        """Run :meth:`verify` in a worker thread, off the event loop.

        Same contract as :meth:`verify` (malformed hashes return
        ``False``, legacy truncation follows
        :attr:`truncate_legacy_bcrypt`); only where the CPU is spent
        changes. Use it from every ``async def`` that checks a password.

        Args:
            plain (str): The plaintext password to verify.
            hashed (str): The previously stored bcrypt hash.

        Returns:
            bool: ``True`` if the password matches.
        """
        return await asyncio.to_thread(self.verify, plain, hashed)

    async def dummy_verify_async(self, plain: str) -> bool:
        """Run :meth:`dummy_verify` in a worker thread, off the event loop.

        The timing defence is unchanged: the unknown-account branch still
        pays one full bcrypt check against the throwaway hash, on the same
        executor a real :meth:`verify_async` uses, so both branches cost
        the same wall-clock time. Two concurrent first calls may each
        build a throwaway hash; the last one written is cached, and both
        still spend the full cost.

        Args:
            plain (str): The submitted plaintext password.

        Returns:
            bool: Always ``False``.
        """
        return await asyncio.to_thread(self.dummy_verify, plain)


DEFAULT_GENERATED_PASSWORD_LENGTH: int = 24
"""Length :func:`generate_password` targets when the policy allows it.

Well above every default floor, and well under the 72-byte bcrypt
ceiling, so the common case needs no clamping in either direction.
"""

_CHARACTER_CLASSES: tuple[str, ...] = (
    string.ascii_lowercase,
    string.ascii_uppercase,
    string.digits,
    "!#$%&*+-=?@^_",
)
"""The four classes ``AUTH_PASSWORD_REQUIRE_COMPLEXITY`` asks for.

The special-character group is deliberately ASCII and free of quotes,
backslashes and spaces: the value travels through ``.env`` files, shell
history and log redaction on its way to a bug report, and every one of
those has a story about the quoting. Every character here is
``not c.isalnum()``, which is exactly the test
:func:`check_password_policy` applies.
"""


_AMBIGUOUS_CHARACTERS: Final[str] = "Il1O0"
"""Visually ambiguous characters removed when ``exclude_ambiguous=True``."""


def generate_password(
    *,
    min_length: int = 8,
    max_bytes: int = 72,
    require_complexity: bool = True,
    exclude_ambiguous: bool = False,
) -> str:
    """Mint a random password that satisfies the configured policy.

    For flows where nobody types a password — the OAuth callback that
    creates an account, an admin provisioning a user — but the column
    is still ``NOT NULL``. The account owner reaches a password of
    their own through the ordinary reset flow; this one only has to be
    unguessable and *accepted*.

    **Compliance is by construction, not by retry.** Drawing from one
    flat alphabet and hoping is the defect this function exists to
    avoid: fed to ``tempest-fastapi-sdk``'s
    ``UserAuthService._enforce_password_policy`` (the same rule as
    :func:`check_password_policy`) with
    complexity on and a 12-character floor, 200 000 samples
    each, ``secrets.token_urlsafe(16)`` was rejected 53.01% of the
    time, ``secrets.token_urlsafe(32)`` 26.54%, and
    ``secrets.token_hex(32)`` 100% (it has neither uppercase nor a
    special character, on every single draw). A generator that passes
    three times in four fails intermittently, in production, inside a
    callback, about a password the user never typed. So one character
    is drawn from each required class first, the rest fills from their
    union, and the result is shuffled with ``secrets.SystemRandom``.

    Every character is ASCII, so the returned length is also the UTF-8
    byte count bcrypt measures — ``max_bytes`` needs no separate
    encoding check.

    Args:
        min_length (int): The policy's ``AUTH_PASSWORD_MIN_LENGTH``.
            Raised to 8 internally when ``require_complexity`` is set,
            mirroring the floor the policy itself applies.
        max_bytes (int): The policy's ``AUTH_PASSWORD_MAX_BYTES``
            (72 by default — the bcrypt limit).
        require_complexity (bool): The policy's
            ``AUTH_PASSWORD_REQUIRE_COMPLEXITY``. Only affects the
            length floor: all four classes are always represented when
            the target length has room for them, since a stronger
            password is never rejected by a laxer policy.
        exclude_ambiguous (bool): When ``True``, omit visually ambiguous
            characters (``I``, ``l``, ``1``, ``O``, ``0``) for legacy flows
            where a human has to transcribe a temporary password or code.
            Defaults to ``False``.

    Returns:
        str: A fresh random password of at least ``min_length``
        characters and at most ``max_bytes`` bytes.

    Raises:
        ValueError: When the policy cannot be satisfied at all —
            ``max_bytes`` below the effective length floor. That is a
            misconfiguration no password could survive, so it surfaces
            here rather than as a validation error later.
    """
    floor = max(min_length, 8) if require_complexity else min_length
    if max_bytes < floor:
        raise ValueError(
            f"password policy is unsatisfiable: max_bytes={max_bytes} is "
            f"below the effective minimum length of {floor}"
        )
    length = min(max(floor, DEFAULT_GENERATED_PASSWORD_LENGTH), max_bytes)
    classes: tuple[str, ...] = (
        tuple(
            "".join(ch for ch in group if ch not in _AMBIGUOUS_CHARACTERS)
            for group in _CHARACTER_CLASSES
        )
        if exclude_ambiguous
        else _CHARACTER_CLASSES
    )
    alphabet = "".join(classes)
    chars: list[str] = []
    if length >= len(classes):
        chars.extend(secrets.choice(group) for group in classes)
    chars.extend(secrets.choice(alphabet) for _ in range(length - len(chars)))
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


__all__: list[str] = [
    "DEFAULT_GENERATED_PASSWORD_LENGTH",
    "PasswordPolicy",
    "PasswordPolicyViolation",
    "PasswordSettingsLike",
    "PasswordUtils",
    "PasswordViolationCodeEnum",
    "check_password_policy",
    "generate_password",
]
