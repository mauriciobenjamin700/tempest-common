"""Magic-byte sniffing for audio, kept out of ``sniff_mime`` on purpose.

A caller that checks an upload with
:func:`~tempest_common.media.sniff_mime` treats ``None`` as "no
signature to compare", so teaching that function about audio would start
refusing files it lets through today. :func:`sniff_audio` is the opt-in for
the endpoint that expects audio.
"""

from __future__ import annotations

from collections.abc import Callable

from tempest_common.media.sniff import HEIC_BRANDS, HEIF_STRUCTURAL_BRANDS

SNIFFABLE_AUDIO_MIMETYPES: frozenset[str] = frozenset(
    {
        "audio/aac",
        "audio/amr",
        "audio/amr-wb",
        "audio/mp4",
        "audio/mpeg",
        "audio/ogg",
        "audio/wav",
        "audio/webm",
    },
)
"""The MIME types :func:`sniff_audio` can answer, in canonical form."""

_AUDIO_ALIASES: dict[str, str] = {
    "application/ogg": "audio/ogg",
    "audio/aacp": "audio/aac",
    "audio/m4a": "audio/mp4",
    "audio/mp3": "audio/mpeg",
    "audio/mpeg3": "audio/mpeg",
    "audio/opus": "audio/ogg",
    "audio/vnd.wave": "audio/wav",
    "audio/vorbis": "audio/ogg",
    "audio/wave": "audio/wav",
    "audio/x-aac": "audio/aac",
    "audio/x-m4a": "audio/mp4",
    "audio/x-mp3": "audio/mpeg",
    "audio/x-mpeg": "audio/mpeg",
    "audio/x-mpeg-3": "audio/mpeg",
    "audio/x-pn-wav": "audio/wav",
    "audio/x-wav": "audio/wav",
}
"""Names browsers, phones and OS MIME tables use for the canonical types."""

_EBML_MAGIC: bytes = b"\x1a\x45\xdf\xa3"
_WEBM_DOCTYPE: bytes = b"\x42\x82\x84webm"
_EBML_HEADER_WINDOW: int = 64

_MP4_BRANDS: frozenset[bytes] = frozenset(
    {b"M4A ", b"M4B ", b"M4P ", b"dash", b"isom", b"mp41", b"mp42"}
    | {b"iso" + bytes([digit]) for digit in b"23456789"},
)
"""``ftyp`` brands of the MP4 family, major or compatible."""

_IMAGE_MAJOR_BRANDS: frozenset[bytes] = (
    HEIC_BRANDS | HEIF_STRUCTURAL_BRANDS | {b"avif", b"avis", b"crx "}
)
"""Major brands of still-image files that also list an MP4 compatible brand.

An AVIF sequence lists ``iso8`` and a Canon CR3 photo lists ``isom``.
"""

_MPEG_VERSION_1: int = 3
_MPEG_VERSION_RESERVED: int = 1
_LAYER_III: int = 1
_MP3_KBPS: dict[bool, tuple[int, ...]] = {
    True: (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    False: (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}
"""Layer III bitrates in kbit/s, for MPEG-1 (``True``) and MPEG-2/2.5."""

_MP3_SAMPLE_RATES: dict[int, tuple[int, int, int]] = {
    3: (44_100, 48_000, 32_000),
    2: (22_050, 24_000, 16_000),
    0: (11_025, 12_000, 8_000),
}
"""Sample rates in Hz by MPEG version bits (3 = MPEG-1, 2 = MPEG-2, 0 = 2.5)."""

_ADTS_HEADER_BYTES: int = 7
_ADTS_SAMPLE_RATES: int = 13


def canonical_audio_mime(mime: str) -> str:
    """Return the canonical name of an audio MIME type.

    Lowercases it, drops the parameters (``audio/webm;codecs=opus``) and
    resolves the aliases browsers and phones send, so a declared
    ``Content-Type`` can be compared with what :func:`sniff_audio` answers.
    A type with no alias comes back lowercased and without parameters.

    Args:
        mime (str): The declared MIME type.

    Returns:
        str: The canonical MIME type (e.g. ``audio/x-m4a`` → ``audio/mp4``).
    """
    bare = mime.partition(";")[0].strip().lower()
    return _AUDIO_ALIASES.get(bare, bare)


def sniff_audio(prefix: bytes) -> str | None:
    """Detect an audio file's MIME type from its leading bytes.

    Recognizes WAV, Ogg, WebM, MP4/M4A, MP3 (an ID3v2 tag or a frame),
    AAC in ADTS and AMR/AMR-WB. Compare the result with
    :func:`canonical_audio_mime` of the declared type.

    What is checked is the **container**. Ogg, WebM and MP4 also carry
    video, and the first bytes do not say which tracks follow: a video in
    one of them answers the ``audio/*`` name too. A file with an ID3v2 tag
    answers ``audio/mpeg`` whatever comes after the tag.

    MP3 and ADTS have no magic number, only a header of a few fixed bits.
    The header fields must be valid and, when ``prefix`` reaches the end of
    the first frame, another frame must start there. An MP3 frame has at
    most 1441 bytes and an ADTS one 8191, so 8200 bytes are enough for that
    second check to always run; on fewer bytes a random file can match.

    Args:
        prefix (bytes): The first bytes of the file.

    Returns:
        str | None: One of :data:`SNIFFABLE_AUDIO_MIMETYPES`, or ``None``
        when no signature matches.
    """
    if prefix[:4] == b"RIFF" and prefix[8:12] == b"WAVE":
        return "audio/wav"
    if prefix.startswith(b"OggS"):
        return "audio/ogg"
    if prefix.startswith(_EBML_MAGIC):
        found = _WEBM_DOCTYPE in prefix[:_EBML_HEADER_WINDOW]
        return "audio/webm" if found else None
    if prefix[4:8] == b"ftyp":
        return "audio/mp4" if _is_mp4_ftyp(prefix) else None
    if prefix.startswith(b"#!AMR-WB\n"):
        return "audio/amr-wb"
    if prefix.startswith(b"#!AMR\n"):
        return "audio/amr"
    if _is_id3v2(prefix) or _has_frames(prefix, _mp3_frame_length):
        return "audio/mpeg"
    if _has_frames(prefix, _adts_frame_length):
        return "audio/aac"
    return None


def _is_mp4_ftyp(prefix: bytes) -> bool:
    """Tell whether an ISO-BMFF ``ftyp`` box belongs to the MP4 family.

    Args:
        prefix (bytes): The first bytes of the file, already known to carry
            ``ftyp`` at ``prefix[4:8]``.

    Returns:
        bool: ``True`` when the major brand, or a compatible brand read up
        to the box size, is in :data:`_MP4_BRANDS` and the major brand is
        not one of a still image.
    """
    major = prefix[8:12]
    if major in _IMAGE_MAJOR_BRANDS:
        return False
    if major in _MP4_BRANDS:
        return True
    box_end = min(int.from_bytes(prefix[:4], "big"), len(prefix))
    return any(
        prefix[offset : offset + 4] in _MP4_BRANDS
        for offset in range(16, box_end - 3, 4)
    )


def _is_id3v2(prefix: bytes) -> bool:
    """Tell whether the bytes start with an ID3v2 tag header.

    Args:
        prefix (bytes): The first bytes of the file.

    Returns:
        bool: ``True`` for ``ID3``, a version whose bytes are not ``0xFF``
        and a size of four bytes below ``0x80``, as the format defines.
    """
    return (
        len(prefix) >= 10
        and prefix.startswith(b"ID3")
        and prefix[3] != 0xFF
        and prefix[4] != 0xFF
        and all(byte < 0x80 for byte in prefix[6:10])
    )


def _has_frames(prefix: bytes, frame_length: Callable[[bytes], int | None]) -> bool:
    """Tell whether the bytes start with a frame followed by another one.

    Args:
        prefix (bytes): The first bytes of the file.
        frame_length (Callable[[bytes], int | None]): Reads a frame header
            and returns the frame's size, or ``None`` when it is not one.

    Returns:
        bool: ``True`` when the first header is valid and so is the header
        right after that frame. When ``prefix`` ends before the second
        header, the first one alone decides.
    """
    first = frame_length(prefix)
    if first is None:
        return False
    following = prefix[first:]
    return len(following) < _ADTS_HEADER_BYTES or frame_length(following) is not None


def _mp3_frame_length(header: bytes) -> int | None:
    """Return the size of an MPEG Layer III frame, or ``None``.

    Args:
        header (bytes): Bytes starting at the candidate frame.

    Returns:
        int | None: The frame size in bytes, or ``None`` when the sync, the
        version, the layer, the bitrate or the sample rate is not valid. The
        free bitrate (index 0) has no size to compute and is refused.
    """
    if len(header) < 4 or header[0] != 0xFF or header[1] & 0xE0 != 0xE0:
        return None
    version = (header[1] >> 3) & 0b11
    layer = (header[1] >> 1) & 0b11
    bitrate_index = header[2] >> 4
    rate_index = (header[2] >> 2) & 0b11
    if (
        version == _MPEG_VERSION_RESERVED
        or layer != _LAYER_III
        or bitrate_index in (0, 15)
        or rate_index == 3
    ):
        return None
    mpeg_1 = version == _MPEG_VERSION_1
    kbps = _MP3_KBPS[mpeg_1][bitrate_index - 1]
    sample_rate = _MP3_SAMPLE_RATES[version][rate_index]
    padding = (header[2] >> 1) & 1
    return (144 if mpeg_1 else 72) * kbps * 1000 // sample_rate + padding


def _adts_frame_length(header: bytes) -> int | None:
    """Return the size of an ADTS frame, or ``None``.

    Args:
        header (bytes): Bytes starting at the candidate frame.

    Returns:
        int | None: The frame size in bytes, header included, or ``None``
        when the sync, the layer, the sample rate or the size is not valid.
    """
    if (
        len(header) < _ADTS_HEADER_BYTES
        or header[0] != 0xFF
        or header[1] & 0xF6 != 0xF0
        or (header[2] >> 2) & 0b1111 >= _ADTS_SAMPLE_RATES
    ):
        return None
    size = (header[3] & 0b11) << 11 | header[4] << 3 | header[5] >> 5
    return size if size > _ADTS_HEADER_BYTES else None


__all__: list[str] = [
    "SNIFFABLE_AUDIO_MIMETYPES",
    "canonical_audio_mime",
    "sniff_audio",
]
