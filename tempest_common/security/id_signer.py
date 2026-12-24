"""A compact, stateless token over one UUID, for QR codes and links.

:func:`~tempest_common.security.sign_path` signs a route path with an expiry,
and an opaque token needs a row in the database. A check-in QR code or a
"confirm your attendance" link needs neither: it carries the id of a record
the server already has, plus the proof that the server wrote it.

The token is ``v<version>.<id as 32 hex digits>.<signature>``, 79 characters
for a one-digit version:

* **Key.** ``HMAC-SHA256(secret, "tempest-common.id-token.v1" NUL context)``,
  never the raw secret, so reusing ``JWT_SECRET`` is safe and a token signed
  for one context does not verify for another.
* **What the MAC covers.** ``v<version>.<id>``, so neither part can be
  rewritten.
* **Encoding.** The whole HMAC-SHA256, URL-safe base64 without padding (43
  characters): the token needs no escaping in a URL.
* **Deterministic.** The same id, context, version and secret always give the
  same token, so a QR code can be drawn again instead of stored.

The id is readable by whoever holds the token (it is signed, not encrypted),
and the token has no expiry and cannot be revoked by itself: look the record
up and check its state after :meth:`IdTokenSigner.verify`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from typing import Final
from uuid import UUID

from tempest_common.security.constant_time import constant_time_equal

_KEY_DERIVATION_LABEL: Final[bytes] = b"tempest-common.id-token.v1\x00"
"""Prefix of the context-bound key derivation, NUL-terminated.

The NUL keeps a ``context`` from extending the label. The ``v1`` here names
the construction, not the ``version`` a caller chooses.
"""

_TOKEN_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"v[1-9][0-9]*\.(?P<id>[0-9a-f]{32})\.[A-Za-z0-9_-]{43}"
)
"""Shape of a token: the only spelling :meth:`IdTokenSigner.sign` writes."""


class IdTokenSigner:
    """Sign a UUID into a compact token and read it back.

    Build one signer per use (``"event-check-in"``, ``"confirm-attendance"``)
    and share the secret: the context keeps their tokens apart. To replace
    the secret without invalidating every token at once, sign with a new
    ``version`` and keep the old signer for reading until its tokens are no
    longer in use::

        def read(token: str) -> UUID | None:
            return current.verify(token) or previous.verify(token)

    Attributes:
        context (str): The use the tokens are bound to.
        version (int): The version written into, and required of, a token.
    """

    def __init__(
        self,
        secret: str | bytes,
        context: str,
        version: int = 1,
    ) -> None:
        """Initialize the signer.

        Only the key derived for ``context`` is kept, not ``secret``.

        Args:
            secret (str | bytes): The application secret. Strings are
                encoded as UTF-8.
            context (str): Label binding the tokens to one use.
            version (int): Version of the tokens, ``>= 1``.

        Raises:
            ValueError: When ``secret`` or ``context`` is empty or only
                whitespace (an empty key makes every token forgeable, an
                empty context defeats the separation), or ``version`` is
                below 1.
        """
        material: bytes = secret.encode("utf-8") if isinstance(secret, str) else secret
        if not material.strip():
            raise ValueError("secret must not be empty")
        if not context.strip():
            raise ValueError("context must not be empty")
        if version < 1:
            raise ValueError("version must be at least 1")
        self.context: str = context
        self.version: int = version
        self._key: bytes = hmac.new(
            material,
            _KEY_DERIVATION_LABEL + context.encode("utf-8"),
            hashlib.sha256,
        ).digest()

    def __repr__(self) -> str:
        """Describe the signer without its key.

        Returns:
            str: The class, the context and the version.
        """
        return (
            f"{type(self).__name__}(context={self.context!r}, version={self.version})"
        )

    def sign(self, id: UUID) -> str:
        """Return the token of ``id``.

        Args:
            id (UUID): The id to sign.

        Returns:
            str: ``v<version>.<hex id>.<signature>``, always the same for the
            same id.
        """
        payload: str = f"v{self.version}.{id.hex}"
        digest: bytes = hmac.new(self._key, payload.encode(), hashlib.sha256).digest()
        signature: str = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        return f"{payload}.{signature}"

    def verify(self, token: str) -> UUID | None:
        """Return the id of ``token``, or ``None`` when it is not ours.

        The token is signed again and compared whole, in constant time, so
        any other spelling of the same id (uppercase, hyphens, base64
        padding) is refused too.

        Args:
            token (str): What the client presented.

        Returns:
            UUID | None: The signed id; ``None`` for a malformed token, an
            altered or truncated signature, another context, another version
            or another secret. Never raises.
        """
        match = _TOKEN_PATTERN.fullmatch(token)
        if match is None:
            return None
        candidate: UUID = UUID(hex=match["id"])
        if not constant_time_equal(self.sign(candidate), token):
            return None
        return candidate


__all__: list[str] = ["IdTokenSigner"]
