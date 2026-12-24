"""The ``typ``, ``amr`` and ``act`` claim vocabulary of the Tempest JWTs.

A single signing secret backs the access token, the refresh token and the
intermediate token that bridges the two steps of an MFA login. Without a
type marker all three verify identically, so a route guard that only reads
``sub`` cannot tell them apart — and the MFA-pending token, handed out
after the password step but *before* the second factor, would authorize
every request as a full session.

These constants are the marker. Stamp one on every token you sign with
:class:`~tempest_common.security.JWTUtils`, and check it with
:func:`token_type_allowed` before trusting the decoded claims. In
``tempest-fastapi-sdk``, ``UserAuthService`` stamps them and
``make_bearer_token_dependency`` accepts only :data:`ACCESS_TOKEN_TYPE`
unless told otherwise.

:func:`token_amr` reads how the session was authenticated (RFC 8176) and
:func:`token_actor` who is acting behind a delegated token (RFC 8693).

Copied from ``tempest_fastapi_sdk.utils.token_types`` (1.9.0) with the same
public names and values.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

ACCESS_TOKEN_TYPE: str = "access"
"""``typ`` of a token that authorizes API calls."""

REFRESH_TOKEN_TYPE: str = "refresh"
"""``typ`` of a token that only buys a new access/refresh pair."""

MFA_TOKEN_TYPE: str = "mfa"
"""``typ`` of the token bridging step one and step two of an MFA login."""

STREAM_TOKEN_TYPE: str = "stream"
"""``typ`` of a short-lived SSE ticket: it opens one event stream and
authorizes nothing else, so the URL it travels in can leak without
leaking a session. In ``tempest-fastapi-sdk`` the ``POST <prefix>/ticket``
route of ``make_sse_router`` mints it."""


DEFAULT_LEGACY_TYPE_CLAIMS: tuple[str, ...] = ("type", "token_type")
"""Claims read as the token type, in order, when ``typ`` is absent.

The two spellings a service that typed its tokens before adopting the SDK
most often used. Reading them by default is what makes a migrated
``{"type": "refresh"}`` token count as a refresh token — refused where
only access tokens are accepted — instead of reaching the untyped fallback
that accepts it under the default ``strict=False``. A token that carries
``typ`` is classified by it first, so the default changes nothing for
it. Pass ``legacy_claims=()`` to stop reading either claim, or your own
tuple to read other names."""


def token_type_allowed(
    payload: Mapping[str, Any],
    accepted: Collection[str],
    *,
    strict: bool = False,
    legacy_claims: Collection[str] = DEFAULT_LEGACY_TYPE_CLAIMS,
) -> bool:
    """Return whether a decoded token's type is one of ``accepted``.

    A token that carries ``typ`` is a plain membership test. Tokens minted
    **before** ``typ`` existed — or by a project calling
    :meth:`~tempest_common.security.JWTUtils.encode` without it — have no
    ``typ``; those pass by default, because rejecting them would log every
    existing session out on upgrade. The two markers ``tempest-fastapi-sdk``
    stamped before ``typ``, ``refresh: True`` and ``purpose: "mfa_pending"``, are
    read as a fallback so an old refresh or MFA-pending token is still
    classified instead of being waved through as an access token.

    Any other ``purpose`` claim is read as the token's type too. A token
    that declares what it is for — ``{"purpose": "password_reset"}``,
    the shape single-use links are commonly signed with — is a
    single-purpose token, never a session, so it passes only where its
    purpose is listed in ``accepted``. Before this, such a token reached
    the untyped fallback and authorized every route guarded with the
    default ``strict=False`` for its whole lifetime:

        >>> token_type_allowed({"purpose": "password_reset"}, [ACCESS_TOKEN_TYPE])
        False
        >>> token_type_allowed({"purpose": "password_reset"}, ["password_reset"])
        True

    That default is right for tokens ``tempest-fastapi-sdk`` minted and wrong
    for everyone else's. A service that already separated access from refresh
    under a claim of its own has no ``typ`` on any legacy token and no
    fallback marker either, so every one of them would reach the untyped
    fallback and authorize any call site for the length of the refresh
    TTL. ``legacy_claims`` names where else to read the type from, and it
    defaults to :data:`DEFAULT_LEGACY_TYPE_CLAIMS` — ``type``, then
    ``token_type`` — so the two common spellings are classified without
    any configuration:

        >>> token_type_allowed({"type": "refresh"}, [ACCESS_TOKEN_TYPE])
        False
        >>> token_type_allowed({"type": "access"}, [ACCESS_TOKEN_TYPE])
        True
        >>> token_type_allowed({"token_type": "refresh"}, [ACCESS_TOKEN_TYPE])
        False

    An explicit ``legacy_claims`` replaces the default rather than adding
    to it; ``legacy_claims=()`` restores the earlier behaviour, where
    those claims were ignored. A claim under another name still
    reaches the untyped fallback, and ``strict`` refuses what stays
    unclassified:

        >>> token_type_allowed({"kind": "refresh"}, [ACCESS_TOKEN_TYPE])
        True
        >>> token_type_allowed(
        ...     {"kind": "refresh"},
        ...     [ACCESS_TOKEN_TYPE],
        ...     strict=True,
        ...     legacy_claims=("kind",),
        ... )
        False

    Args:
        payload (Mapping[str, Any]): Decoded, signature-verified claims.
        accepted (Collection[str]): Token types the call site allows.
        strict (bool): Reject a payload whose type cannot be determined
            instead of accepting it. Leaves the migration window closed at
            the cost of logging out sessions minted before ``typ``.
        legacy_claims (Collection[str]): Extra claim names to read the
            type from, in order, when ``typ`` is absent. Defaults to
            :data:`DEFAULT_LEGACY_TYPE_CLAIMS` (``type``, ``token_type``);
            an explicit value replaces it, and ``()`` reads none.

    Returns:
        bool: ``True`` when the token may be used at this call site.
    """
    declared = payload.get("typ")
    if not isinstance(declared, str):
        for claim in legacy_claims:
            candidate = payload.get(claim)
            if isinstance(candidate, str):
                declared = candidate
                break
    if isinstance(declared, str):
        return declared in accepted
    if payload.get("refresh") is True:
        return REFRESH_TOKEN_TYPE in accepted
    purpose = payload.get("purpose")
    if purpose == "mfa_pending":
        return MFA_TOKEN_TYPE in accepted
    if purpose is not None:
        return isinstance(purpose, str) and purpose in accepted
    return not strict


AMR_CLAIM: str = "amr"
"""Claim listing how the session was authenticated (RFC 8176, ``amr``)."""

AMR_PASSWORD: str = "pwd"
"""``amr`` value for a password check (RFC 8176)."""

AMR_OTP: str = "otp"
"""``amr`` value for a one-time code — a TOTP code or a single-use
recovery code, both of which RFC 8176 files under "one-time password"."""

AMR_HARDWARE_KEY: str = "hwk"
"""``amr`` value for a WebAuthn assertion (RFC 8176: proof of possession of
a hardware-secured key)."""

AMR_EXTERNAL: str = "ext"
"""``amr`` value for a session that an OAuth provider authenticated. Not in
the RFC 8176 registry: the service cannot see which methods the provider
used, so it records only that the proof happened elsewhere."""

AMR_EMAIL_LINK: str = "email"
"""``amr`` value for a session opened by a single-use emailed link — account
activation or password reset. Not in the RFC 8176 registry, like
:data:`AMR_EXTERNAL`: the request proved control of the mailbox, not
knowledge of the password, and RFC 8176 has no value for that. Kept out of
:data:`MFA_AMR_METHODS`, so a second-factor gate refuses it, and
deliberately not ``otp``: a link is one factor, and calling it a one-time
password would let it pass the second-factor gate."""

PASSWORD_AMR: tuple[str, ...] = (AMR_PASSWORD,)
"""``amr`` of a session opened with the password alone."""

MFA_AMR: tuple[str, ...] = (AMR_PASSWORD, AMR_OTP)
"""``amr`` of a session that passed the password and the second factor."""

MFA_AMR_METHODS: frozenset[str] = frozenset({AMR_OTP})
"""The ``amr`` values that prove a second factor by default."""


ACT_CLAIM: str = "act"
"""Claim naming the actor behind a delegated token (RFC 8693, ``act``).

An impersonation handler (``tempest-fastapi-sdk``'s admin has one) stamps
``{"sub": <operator id>}`` here; read it with :func:`token_actor`."""


def token_actor(payload: Mapping[str, Any]) -> str | None:
    """Return who is acting behind a decoded token, if anyone.

    A token an operator signed to impersonate a user carries
    ``act = {"sub": <operator id>}`` (RFC 8693); the user's own tokens carry
    no ``act``. A route that must not run under an impersonated session —
    changing the password, moving money — refuses when this is not
    ``None``:

        >>> token_actor({"sub": "u1", "act": {"sub": "op7"}})
        'op7'
        >>> token_actor({"sub": "u1"}) is None
        True

    Args:
        payload (Mapping[str, Any]): Decoded, signature-verified claims.

    Returns:
        str | None: The actor's ``sub``; ``None`` only when the claim is
        absent. A malformed ``act`` (not an object with a string ``sub``)
        comes back as ``"unknown"``, so a guard never reads a broken
        delegation as the user's own session.
    """
    raw = payload.get(ACT_CLAIM)
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        actor = raw.get("sub")
        if isinstance(actor, str) and actor:
            return actor
    return "unknown"


def token_amr(payload: Mapping[str, Any]) -> tuple[str, ...] | None:
    """Return the ``amr`` methods of a decoded token.

    Args:
        payload (Mapping[str, Any]): Decoded, signature-verified claims.

    Returns:
        tuple[str, ...] | None: The methods, in the order they were
        stamped. ``None`` when the claim is absent or is not a list of
        strings — a token minted before the claim existed, or by someone
        else. Callers treat ``None`` as "no second factor proven", so the
        rollout window never counts an unknown session as MFA.
    """
    raw = payload.get(AMR_CLAIM)
    if not isinstance(raw, list | tuple):
        return None
    if not all(isinstance(method, str) for method in raw):
        return None
    return tuple(raw)


__all__: list[str] = [
    "ACCESS_TOKEN_TYPE",
    "ACT_CLAIM",
    "AMR_CLAIM",
    "AMR_EMAIL_LINK",
    "AMR_EXTERNAL",
    "AMR_HARDWARE_KEY",
    "AMR_OTP",
    "AMR_PASSWORD",
    "DEFAULT_LEGACY_TYPE_CLAIMS",
    "MFA_AMR",
    "MFA_AMR_METHODS",
    "MFA_TOKEN_TYPE",
    "PASSWORD_AMR",
    "REFRESH_TOKEN_TYPE",
    "STREAM_TOKEN_TYPE",
    "token_actor",
    "token_amr",
    "token_type_allowed",
]
