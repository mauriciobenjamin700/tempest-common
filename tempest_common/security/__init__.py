"""Secret handling: tokens, TOTP, passwords, JWT, signed URLs, webhooks, throttle.

* :func:`constant_time_equal` — compare a client-supplied string with a
  secret in constant time, whatever characters it holds.
* :func:`generate_opaque_token` / :func:`hash_opaque_token` /
  :func:`verify_opaque_token` — single-use tokens (password reset, magic
  link, invitation) stored only as their SHA-256 digest.
* :class:`TOTPHelper`, :func:`provisioning_qr_terminal` and
  :func:`provisioning_qr_data_uri` — RFC 6238 codes and the provisioning QR
  code. They need the ``[totp]`` extra (``pyotp`` and ``segno``), imported
  at the first call, so importing this package never requires it.
* :class:`PasswordUtils` (bcrypt, the ``[password]`` extra),
  :class:`PasswordPolicy`, :func:`check_password_policy` and
  :func:`generate_password` — hash, check and mint passwords.
* :class:`JWTUtils` (PyJWT, the ``[jwt]`` extra) — encode and verify JWTs;
  :class:`DeferredJWTUtils` takes its key after construction.
* :func:`token_type_allowed`, :func:`token_amr` and :func:`token_actor`, with
  the ``typ``/``amr``/``act`` constants — what a decoded token may be used
  for, how the session was authenticated and who acts behind it.
* :func:`token_deadline` — the event-loop time at which an accepted token
  expires, to close the connection it opened.
* :class:`IdTokenSigner` — a compact stateless token over one UUID.
* :func:`sign_path` / :func:`verify_path` — short-lived signed URLs to the
  app's own routes.
* :class:`WebhookSignatureVerifier` (HMAC) and
  :class:`RSAWebhookSignatureVerifier` (RSA, ``cryptography`` from the
  ``[storage-encryption]`` extra) — tell a provider's webhook from a forged
  one.
* :func:`check_vapid_subject` — refuse a VAPID ``sub`` no push signature
  accepts, where the configuration is read.
* :class:`AttemptThrottle` and :class:`InMemoryThrottleBackend` — a
  fixed-window failure counter for login, OTP and code verification.

The refusals are the framework-free classes of
:mod:`tempest_common.security.errors` (:class:`PasswordTooLongError`,
:class:`InvalidTokenError`...), always built through
:func:`tempest_common.errors.make_error` so a web layer can register its own.
"""

from tempest_common.security.constant_time import (
    constant_time_equal as constant_time_equal,
)
from tempest_common.security.errors import (
    ExpiredSignedURLError as ExpiredSignedURLError,
)
from tempest_common.security.errors import ExpiredTokenError as ExpiredTokenError
from tempest_common.security.errors import (
    InvalidSignedURLError as InvalidSignedURLError,
)
from tempest_common.security.errors import InvalidTokenError as InvalidTokenError
from tempest_common.security.errors import (
    PasswordTooLongError as PasswordTooLongError,
)
from tempest_common.security.id_signer import IdTokenSigner as IdTokenSigner
from tempest_common.security.jwt import DeferredJWTUtils as DeferredJWTUtils
from tempest_common.security.jwt import JWTUtils as JWTUtils
from tempest_common.security.opaque_token import (
    generate_opaque_token as generate_opaque_token,
)
from tempest_common.security.opaque_token import (
    hash_opaque_token as hash_opaque_token,
)
from tempest_common.security.opaque_token import (
    verify_opaque_token as verify_opaque_token,
)
from tempest_common.security.password import (
    DEFAULT_GENERATED_PASSWORD_LENGTH as DEFAULT_GENERATED_PASSWORD_LENGTH,
)
from tempest_common.security.password import PasswordPolicy as PasswordPolicy
from tempest_common.security.password import (
    PasswordPolicyViolation as PasswordPolicyViolation,
)
from tempest_common.security.password import (
    PasswordSettingsLike as PasswordSettingsLike,
)
from tempest_common.security.password import PasswordUtils as PasswordUtils
from tempest_common.security.password import (
    PasswordViolationCodeEnum as PasswordViolationCodeEnum,
)
from tempest_common.security.password import (
    check_password_policy as check_password_policy,
)
from tempest_common.security.password import generate_password as generate_password
from tempest_common.security.signed_url import (
    SIGNED_URL_EXPIRES_PARAM as SIGNED_URL_EXPIRES_PARAM,
)
from tempest_common.security.signed_url import (
    SIGNED_URL_SIGNATURE_PARAM as SIGNED_URL_SIGNATURE_PARAM,
)
from tempest_common.security.signed_url import sign_path as sign_path
from tempest_common.security.signed_url import verify_path as verify_path
from tempest_common.security.throttle import AttemptThrottle as AttemptThrottle
from tempest_common.security.throttle import BlockedKey as BlockedKey
from tempest_common.security.throttle import (
    InMemoryThrottleBackend as InMemoryThrottleBackend,
)
from tempest_common.security.throttle import ThrottleBackend as ThrottleBackend
from tempest_common.security.throttle import ThrottleStatus as ThrottleStatus
from tempest_common.security.throttle import glob_escape as glob_escape
from tempest_common.security.throttle import (
    login_throttle_key as login_throttle_key,
)
from tempest_common.security.token_lifetime import token_deadline as token_deadline
from tempest_common.security.token_lifetime import (
    unverified_jwt_expiry as unverified_jwt_expiry,
)
from tempest_common.security.token_types import ACCESS_TOKEN_TYPE as ACCESS_TOKEN_TYPE
from tempest_common.security.token_types import ACT_CLAIM as ACT_CLAIM
from tempest_common.security.token_types import AMR_CLAIM as AMR_CLAIM
from tempest_common.security.token_types import AMR_EMAIL_LINK as AMR_EMAIL_LINK
from tempest_common.security.token_types import AMR_EXTERNAL as AMR_EXTERNAL
from tempest_common.security.token_types import AMR_HARDWARE_KEY as AMR_HARDWARE_KEY
from tempest_common.security.token_types import AMR_OTP as AMR_OTP
from tempest_common.security.token_types import AMR_PASSWORD as AMR_PASSWORD
from tempest_common.security.token_types import (
    DEFAULT_LEGACY_TYPE_CLAIMS as DEFAULT_LEGACY_TYPE_CLAIMS,
)
from tempest_common.security.token_types import MFA_AMR as MFA_AMR
from tempest_common.security.token_types import MFA_AMR_METHODS as MFA_AMR_METHODS
from tempest_common.security.token_types import MFA_TOKEN_TYPE as MFA_TOKEN_TYPE
from tempest_common.security.token_types import PASSWORD_AMR as PASSWORD_AMR
from tempest_common.security.token_types import REFRESH_TOKEN_TYPE as REFRESH_TOKEN_TYPE
from tempest_common.security.token_types import STREAM_TOKEN_TYPE as STREAM_TOKEN_TYPE
from tempest_common.security.token_types import token_actor as token_actor
from tempest_common.security.token_types import token_amr as token_amr
from tempest_common.security.token_types import token_type_allowed as token_type_allowed
from tempest_common.security.totp import (
    PROVISIONING_QR_BORDER as PROVISIONING_QR_BORDER,
)
from tempest_common.security.totp import (
    PROVISIONING_QR_ERROR as PROVISIONING_QR_ERROR,
)
from tempest_common.security.totp import (
    PROVISIONING_QR_SCALE as PROVISIONING_QR_SCALE,
)
from tempest_common.security.totp import (
    ProvisioningQrBackground as ProvisioningQrBackground,
)
from tempest_common.security.totp import ProvisioningQrKind as ProvisioningQrKind
from tempest_common.security.totp import TOTPHelper as TOTPHelper
from tempest_common.security.totp import (
    provisioning_qr_data_uri as provisioning_qr_data_uri,
)
from tempest_common.security.totp import (
    provisioning_qr_terminal as provisioning_qr_terminal,
)
from tempest_common.security.vapid import VAPID_SUBJECT_PATTERN as VAPID_SUBJECT_PATTERN
from tempest_common.security.vapid import check_vapid_subject as check_vapid_subject
from tempest_common.security.vapid import (
    is_valid_vapid_subject as is_valid_vapid_subject,
)
from tempest_common.security.webhooks import (
    RSAWebhookSignatureVerifier as RSAWebhookSignatureVerifier,
)
from tempest_common.security.webhooks import (
    WebhookSignatureVerifier as WebhookSignatureVerifier,
)

__all__: list[str] = [
    "ACCESS_TOKEN_TYPE",
    "ACT_CLAIM",
    "AMR_CLAIM",
    "AMR_EMAIL_LINK",
    "AMR_EXTERNAL",
    "AMR_HARDWARE_KEY",
    "AMR_OTP",
    "AMR_PASSWORD",
    "DEFAULT_GENERATED_PASSWORD_LENGTH",
    "DEFAULT_LEGACY_TYPE_CLAIMS",
    "MFA_AMR",
    "MFA_AMR_METHODS",
    "MFA_TOKEN_TYPE",
    "PASSWORD_AMR",
    "PROVISIONING_QR_BORDER",
    "PROVISIONING_QR_ERROR",
    "PROVISIONING_QR_SCALE",
    "REFRESH_TOKEN_TYPE",
    "SIGNED_URL_EXPIRES_PARAM",
    "SIGNED_URL_SIGNATURE_PARAM",
    "STREAM_TOKEN_TYPE",
    "VAPID_SUBJECT_PATTERN",
    "AttemptThrottle",
    "BlockedKey",
    "DeferredJWTUtils",
    "ExpiredSignedURLError",
    "ExpiredTokenError",
    "IdTokenSigner",
    "InMemoryThrottleBackend",
    "InvalidSignedURLError",
    "InvalidTokenError",
    "JWTUtils",
    "PasswordPolicy",
    "PasswordPolicyViolation",
    "PasswordSettingsLike",
    "PasswordTooLongError",
    "PasswordUtils",
    "PasswordViolationCodeEnum",
    "ProvisioningQrBackground",
    "ProvisioningQrKind",
    "RSAWebhookSignatureVerifier",
    "TOTPHelper",
    "ThrottleBackend",
    "ThrottleStatus",
    "WebhookSignatureVerifier",
    "check_password_policy",
    "check_vapid_subject",
    "constant_time_equal",
    "generate_opaque_token",
    "generate_password",
    "glob_escape",
    "hash_opaque_token",
    "is_valid_vapid_subject",
    "login_throttle_key",
    "provisioning_qr_data_uri",
    "provisioning_qr_terminal",
    "sign_path",
    "token_actor",
    "token_amr",
    "token_deadline",
    "token_type_allowed",
    "unverified_jwt_expiry",
    "verify_opaque_token",
    "verify_path",
]
