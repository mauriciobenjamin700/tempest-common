"""The upload record and header codecs of the tus 1.0.0 protocol.

Nothing here does I/O: :class:`TusUpload` is the state a store persists,
and the helpers parse and build ``Upload-Metadata`` and HTTP date headers.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import format_datetime
from typing import Any

from tempest_common.errors import make_error
from tempest_common.storage.errors import TusInvalidHeaderError
from tempest_common.text import normalize_unicode

TUS_VERSION: str = "1.0.0"
"""The tus protocol version, sent as ``Tus-Resumable``."""

TUS_UPLOAD_ID_PATTERN: re.Pattern[str] = re.compile(r"\A[A-Za-z0-9_-]{16,128}\Z")
"""Shape of an upload id a store accepts (anchored with ``\\A``/``\\Z``)."""

_METADATA_KEY_PATTERN: re.Pattern[str] = re.compile(r"^[^\s,]+$")
_FILENAME_KEYS: tuple[str, ...] = ("filename", "name")
_FILENAME_EXTRA_CHARS: frozenset[str] = frozenset({"-", "_", ".", " ", "(", ")"})
_FILENAME_MARK_CATEGORIES: frozenset[str] = frozenset({"Mn", "Mc"})
_FILENAME_MAX_LENGTH: int = 255


def parse_upload_metadata(header: str | None) -> dict[str, str]:
    """Decode an ``Upload-Metadata`` header.

    Args:
        header (str | None): Raw header value. ``None`` or blank yields ``{}``.

    Returns:
        dict[str, str]: Decoded key/value pairs.

    Raises:
        TusInvalidHeaderError: When a key is repeated or malformed, or a
            value is not padded base64 of UTF-8 text.
    """
    if header is None or not header.strip():
        return {}
    result: dict[str, str] = {}
    for raw_pair in header.split(","):
        pair = raw_pair.strip()
        key, _, encoded = pair.partition(" ")
        encoded = encoded.strip()
        if not key or not _METADATA_KEY_PATTERN.fullmatch(key) or key in result:
            raise make_error(
                TusInvalidHeaderError,
                details={"header": "Upload-Metadata"},
            )
        try:
            value = base64.b64decode(encoded, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            raise make_error(
                TusInvalidHeaderError,
                details={"header": "Upload-Metadata"},
            ) from None
        result[key] = value
    return result


def encode_upload_metadata(metadata: dict[str, str]) -> str:
    """Encode metadata back into an ``Upload-Metadata`` header value.

    Args:
        metadata (dict[str, str]): Plain key/value pairs.

    Returns:
        str: ``key base64(value)`` pairs joined by commas.
    """
    return ",".join(
        f"{key} {base64.b64encode(value.encode('utf-8')).decode('ascii')}"
        for key, value in metadata.items()
    )


def http_date(moment: datetime) -> str:
    """Format a moment as an RFC 9110 date (for ``Upload-Expires``).

    Args:
        moment (datetime): An aware datetime.

    Returns:
        str: RFC 9110 GMT date string.
    """
    return format_datetime(moment.astimezone(UTC), usegmt=True)


def sanitize_upload_filename(name: str | None) -> str | None:
    """Reduce a client-supplied file name to a safe base name.

    Args:
        name (str | None): Raw filename from metadata.

    Returns:
        str | None: Sanitized base name, or ``None`` when unusable.
    """
    if not name:
        return None
    base = re.split(r"[\\/]", name)[-1]
    normalized = normalize_unicode(base)
    kept: list[str] = []
    has_base = False
    for char in normalized:
        if char.isalnum():
            kept.append(char)
            has_base = True
        elif unicodedata.category(char) in _FILENAME_MARK_CATEGORIES:
            if has_base:
                kept.append(char)
        elif char in _FILENAME_EXTRA_CHARS:
            kept.append(char)
            has_base = False
        else:
            has_base = False
    cleaned = "".join(kept).strip()
    cleaned = cleaned.lstrip(".").strip()
    if not cleaned:
        return None
    return cleaned[:_FILENAME_MAX_LENGTH]


@dataclass
class TusUpload:
    """One resumable upload record persisted by a :class:`TusStore`.

    Attributes:
        id (str): Unguessable upload identifier.
        length (int): Total size declared in ``Upload-Length``.
        offset (int): Bytes stored so far.
        metadata (dict[str, str]): Decoded ``Upload-Metadata`` pairs.
        owner (str | None): Owner identifier, or ``None`` for anonymous.
        created_at (datetime): Creation time, UTC.
        expires_at (datetime | None): Expiry for incomplete uploads.
        idempotency_digest (str | None): SHA-256 of owner and idempotency key.
        notified (bool): Whether completion callback succeeded.
    """

    id: str
    length: int
    offset: int = 0
    metadata: dict[str, str] = field(default_factory=dict)
    owner: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    idempotency_digest: str | None = None
    notified: bool = False

    @property
    def completed(self) -> bool:
        """Whether every declared byte is stored.

        Returns:
            bool: ``offset >= length``.
        """
        return self.offset >= self.length

    @property
    def filename(self) -> str | None:
        """Sanitized client filename read from ``filename`` or ``name``.

        Returns:
            str | None: Safe name, or ``None`` when absent or unusable.
        """
        for key in _FILENAME_KEYS:
            cleaned = sanitize_upload_filename(self.metadata.get(key))
            if cleaned is not None:
                return cleaned
        return None

    def is_expired(self, now: datetime | None = None) -> bool:
        """Whether this upload is incomplete and past ``expires_at``.

        Args:
            now (datetime | None): Reference moment; defaults to UTC now.

        Returns:
            bool: ``True`` when the upload can no longer be resumed.
        """
        if self.completed or self.expires_at is None:
            return False
        return (now or datetime.now(UTC)) >= self.expires_at

    def to_json(self) -> str:
        """Serialize the record to JSON.

        Returns:
            str: JSON representation.
        """
        payload: dict[str, Any] = {
            "id": self.id,
            "length": self.length,
            "offset": self.offset,
            "metadata": self.metadata,
            "owner": self.owner,
            "created_at": self.created_at.isoformat(),
            "expires_at": None
            if self.expires_at is None
            else self.expires_at.isoformat(),
            "idempotency_digest": self.idempotency_digest,
            "notified": self.notified,
        }
        return json.dumps(payload, ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str | bytes) -> TusUpload:
        """Rebuild a record written by :meth:`to_json`.

        Args:
            raw (str | bytes): Stored JSON payload.

        Returns:
            TusUpload: The deserialized record.
        """
        data: dict[str, Any] = json.loads(raw)
        expires_raw: str | None = data.get("expires_at")
        return cls(
            id=str(data["id"]),
            length=int(data["length"]),
            offset=int(data["offset"]),
            metadata={
                str(k): str(v) for k, v in dict(data.get("metadata") or {}).items()
            },
            owner=None if data.get("owner") is None else str(data["owner"]),
            created_at=datetime.fromisoformat(str(data["created_at"])),
            expires_at=None
            if expires_raw is None
            else datetime.fromisoformat(expires_raw),
            idempotency_digest=data.get("idempotency_digest"),
            notified=bool(data.get("notified", False)),
        )


__all__: list[str] = [
    "TUS_UPLOAD_ID_PATTERN",
    "TUS_VERSION",
    "TusUpload",
    "encode_upload_metadata",
    "http_date",
    "parse_upload_metadata",
    "sanitize_upload_filename",
]
