"""Secret handling: constant-time comparison, opaque tokens and TOTP.

* :func:`constant_time_equal` — compare a client-supplied string with a
  secret in constant time, whatever characters it holds.
* :func:`generate_opaque_token` / :func:`hash_opaque_token` /
  :func:`verify_opaque_token` — single-use tokens (password reset, magic
  link, invitation) stored only as their SHA-256 digest.
* :class:`TOTPHelper`, :func:`provisioning_qr_terminal` and
  :func:`provisioning_qr_data_uri` — RFC 6238 codes and the provisioning QR
  code. They need the ``[totp]`` extra (``pyotp`` and ``segno``), imported
  at the first call, so importing this package never requires it.
"""

from tempest_common.security.constant_time import (
    constant_time_equal as constant_time_equal,
)
from tempest_common.security.opaque_token import (
    generate_opaque_token as generate_opaque_token,
)
from tempest_common.security.opaque_token import (
    hash_opaque_token as hash_opaque_token,
)
from tempest_common.security.opaque_token import (
    verify_opaque_token as verify_opaque_token,
)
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

__all__: list[str] = [
    "PROVISIONING_QR_BORDER",
    "PROVISIONING_QR_ERROR",
    "PROVISIONING_QR_SCALE",
    "ProvisioningQrBackground",
    "ProvisioningQrKind",
    "TOTPHelper",
    "constant_time_equal",
    "generate_opaque_token",
    "hash_opaque_token",
    "provisioning_qr_data_uri",
    "provisioning_qr_terminal",
    "verify_opaque_token",
]
