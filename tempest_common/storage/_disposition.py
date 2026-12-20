"""RFC 6266 ``Content-Disposition`` builder without web-framework imports.

Ported from ``tempest-fastapi-sdk``'s ``utils/download.py`` so
:mod:`tempest_common.storage.presign` can build safe download overrides
without importing FastAPI or Starlette.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

INLINE_SAFE_MEDIA_TYPES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "audio/aac",
        "audio/flac",
        "audio/mp4",
        "audio/mpeg",
        "audio/ogg",
        "audio/wav",
        "audio/webm",
        "audio/x-wav",
        "image/avif",
        "image/gif",
        "image/jpeg",
        "image/png",
        "image/webp",
        "text/plain",
        "video/mp4",
        "video/ogg",
        "video/quicktime",
        "video/webm",
    }
)
"""Media types a download may serve ``inline`` when the caller asks for it."""

_UNSAFE_MEDIA_TYPE_CHARS: frozenset[str] = frozenset({",", "\r", "\n"})


def _is_inline_safe(media_type: str | None) -> bool:
    """Tell whether ``media_type`` may be served ``inline``.

    Args:
        media_type (str | None): The response content type, with or without
            parameters. ``None`` means unknown at build time.

    Returns:
        bool: ``True`` only for a single safe type in
        :data:`INLINE_SAFE_MEDIA_TYPES`.
    """
    if media_type is None:
        return False
    if any(char in media_type for char in _UNSAFE_MEDIA_TYPE_CHARS):
        return False
    essence: str = media_type.split(";", 1)[0].strip().lower()
    return essence in INLINE_SAFE_MEDIA_TYPES


def _strip_control_chars(value: str) -> str:
    """Return ``value`` without C0/C1 control characters or ``DEL``.

    Args:
        value (str): The raw, client-supplied name.

    Returns:
        str: The same text with every non-printable character removed.
    """
    return "".join(
        char for char in value if not (ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F)
    )


def build_content_disposition(
    filename: str,
    *,
    as_attachment: bool = True,
    media_type: str | None = None,
) -> str:
    """Build an RFC 6266 ``Content-Disposition`` header value.

    Emits both an ASCII ``filename`` fallback and a UTF-8 ``filename*``
    parameter (RFC 5987). ``inline`` is granted only when
    ``as_attachment`` is ``False`` and ``media_type`` is in
    :data:`INLINE_SAFE_MEDIA_TYPES`.

    Args:
        filename (str): Client-visible filename; reduced to its basename
            with control characters stripped.
        as_attachment (bool): ``True`` forces ``attachment``; ``False``
            requests ``inline`` for safe media types.
        media_type (str | None): Content type carried by the response.

    Returns:
        str: A single-line ``Content-Disposition`` header value.
    """
    inline: bool = not as_attachment and _is_inline_safe(media_type)
    disposition: str = "inline" if inline else "attachment"
    sanitized: str = _strip_control_chars(filename)
    safe_name: str = Path(sanitized).name or "download"
    ascii_fallback: str = safe_name.encode("ascii", "ignore").decode("ascii")
    ascii_fallback = ascii_fallback.replace("\\", "_").replace('"', "_")
    if not ascii_fallback:
        ascii_fallback = "download"
    encoded: str = quote(safe_name, safe="")
    return f"{disposition}; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded}"


__all__: list[str] = [
    "INLINE_SAFE_MEDIA_TYPES",
    "build_content_disposition",
]
