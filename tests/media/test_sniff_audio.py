"""``sniff_audio``, ``canonical_audio_mime`` and what they must not touch.

The samples marked "ffmpeg" are the first bytes of a one-second sine wave
encoded by ffmpeg 6.1.1. The AMR ones are the magic numbers of RFC 4867,
section 5: this ffmpeg build has no AMR encoder.
"""

from __future__ import annotations

import random

import pytest

from tempest_common.media import (
    SNIFFABLE_AUDIO_MIMETYPES,
    SNIFFABLE_MIMETYPES,
    canonical_audio_mime,
    sniff_audio,
    sniff_mime,
)

SAMPLES: dict[str, tuple[str, str]] = {
    "wav (ffmpeg)": (
        "52494646ce58010057415645666d7420100000000100010044ac0000",
        "audio/wav",
    ),
    "ogg opus (ffmpeg)": (
        "4f676753000200000000000000004d8972de0000000092b4a8d801134f70757348656164",
        "audio/ogg",
    ),
    "ogg vorbis (ffmpeg)": (
        "4f67675300020000000000000000de102d8e00000000a9d56182011e01766f72626973",
        "audio/ogg",
    ),
    "webm (ffmpeg)": (
        "1a45dfa39f4286810142f7810142f2810442f381084282847765626d42878104",
        "audio/webm",
    ),
    "m4a (ffmpeg)": (
        "0000001c667479704d344120000002004d34412069736f6d69736f32",
        "audio/mp4",
    ),
    "mp4 (ffmpeg)": (
        "0000001c6674797069736f6d0000020069736f6d69736f326d703431",
        "audio/mp4",
    ),
    "3gp, by a compatible brand (ffmpeg)": (
        "0000001c6674797033677034000002003367703469736f6d69736f32",
        "audio/mp4",
    ),
    "mp3 with an ID3v2.4 tag (ffmpeg)": (
        "49443304000000000023545353450000000f0000034c61766636302e",
        "audio/mpeg",
    ),
    "mp3 frame, MPEG-1 (ffmpeg)": ("fffb50c400000a2c432e5594", "audio/mpeg"),
    "mp3 frame, MPEG-2 (ffmpeg)": ("fff370c00000000000000000", "audio/mpeg"),
    "mp3 frame, MPEG-2.5 (ffmpeg)": ("ffe338c00000000000000000", "audio/mpeg"),
    "aac adts (ffmpeg)": ("fff15040213ffcde02004c6176633630", "audio/aac"),
    "amr": (b"#!AMR\n\x3c".hex(), "audio/amr"),
    "amr-wb": (b"#!AMR-WB\n\x44".hex(), "audio/amr-wb"),
}

NOT_AUDIO: dict[str, bytes] = {
    "empty": b"",
    "one byte": b"\xff",
    "text": b"plain text content here",
    "html": b"<!DOCTYPE html><script>alert(1)</script>",
    "jpeg": b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 16,
    "utf-16 text": "olá, mundo".encode("utf-16"),
    "webp": b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 8,
    "avi": b"RIFF\x24\x00\x00\x00AVI LIST" + b"\x00" * 8,
    "matroska (ffmpeg)": bytes.fromhex(
        "1a45dfa3a34286810142f7810142f2810442f381084282886d6174726f736b6142878104"
    ),
    "quicktime (ffmpeg)": bytes.fromhex(
        "000000146674797071742020000002007174202000000008776964650000231f"
    ),
    "flac (ffmpeg)": bytes.fromhex("664c614300000022120012000002f10004f30ac4"),
    "mp2 frame, Layer II (ffmpeg)": bytes.fromhex("fffde0c4ecccbdcbcccffffffd08"),
    "heic": b"\x00\x00\x00\x1cftypheic\x00\x00\x00\x00mif1heicmiaf",
    "avif sequence": b"\x00\x00\x00\x20ftypavis\x00\x00\x00\x00avismsf1iso8mif1",
    "canon cr3": b"\x00\x00\x00\x18ftypcrx \x00\x00\x00\x01crx isom",
    "id3 with an invalid size": b"ID3\x04\x00\x00\x80\x00\x00\x00",
    "mp3 sync, reserved version": b"\xff\xeb\x50\xc4" + b"\x00" * 12,
    "mp3 sync, bad bitrate": b"\xff\xfb\xf0\xc4" + b"\x00" * 12,
    "mp3 sync, bad sample rate": b"\xff\xfb\x5c\xc4" + b"\x00" * 12,
    "adts sync, bad sample rate": b"\xff\xf1\x7c\x40\x21\x3f\xfc" + b"\x00" * 12,
    "adts sync, empty frame": b"\xff\xf1\x50\x40\x00\x00\x00" + b"\x00" * 12,
}


@pytest.mark.parametrize("name", SAMPLES)
def test_recognizes(name: str) -> None:
    payload, expected = SAMPLES[name]
    assert sniff_audio(bytes.fromhex(payload)) == expected
    assert expected in SNIFFABLE_AUDIO_MIMETYPES


def test_every_answer_has_a_sample() -> None:
    assert {mime for _, mime in SAMPLES.values()} == SNIFFABLE_AUDIO_MIMETYPES


@pytest.mark.parametrize("name", NOT_AUDIO)
def test_refuses(name: str) -> None:
    assert sniff_audio(NOT_AUDIO[name]) is None


def test_random_bytes_do_not_match() -> None:
    """Seeded, so the answer is the same on every run."""
    source = random.Random(1226)
    matches = [
        payload[:8].hex()
        for payload in (source.randbytes(8200) for _ in range(20_000))
        if sniff_audio(payload) is not None
    ]
    assert matches == []


class TestSecondFrame:
    """A lone valid header is not enough when the next frame is in sight."""

    @pytest.mark.parametrize(
        ("header", "size", "mime"),
        [
            ("fffb50c4", 208, "audio/mpeg"),
            ("fffb52c4", 209, "audio/mpeg"),
            ("fff370c0", 182, "audio/mpeg"),
            ("ffe338c0", 216, "audio/mpeg"),
            ("fff15040213ffc", 265, "audio/aac"),
        ],
    )
    def test_the_next_frame_decides(self, header: str, size: int, mime: str) -> None:
        start = bytes.fromhex(header)
        frame = start.ljust(size, b"\x00")
        assert sniff_audio(frame + frame) == mime
        assert sniff_audio(frame + b"\x00" * 64) is None
        assert sniff_audio(frame) == mime


class TestCanonicalAudioMime:
    @pytest.mark.parametrize(
        ("declared", "canonical"),
        [
            ("audio/webm;codecs=opus", "audio/webm"),
            ("Audio/OGG; codecs=opus", "audio/ogg"),
            ("audio/x-wav", "audio/wav"),
            ("audio/wave", "audio/wav"),
            ("audio/vnd.wave", "audio/wav"),
            ("audio/mp3", "audio/mpeg"),
            ("audio/x-m4a", "audio/mp4"),
            ("audio/m4a", "audio/mp4"),
            ("audio/x-aac", "audio/aac"),
            ("audio/opus", "audio/ogg"),
            ("audio/flac", "audio/flac"),
            ("image/png", "image/png"),
        ],
    )
    def test_resolves(self, declared: str, canonical: str) -> None:
        assert canonical_audio_mime(declared) == canonical

    @pytest.mark.parametrize("mime", sorted(SNIFFABLE_AUDIO_MIMETYPES))
    def test_a_canonical_name_is_kept(self, mime: str) -> None:
        assert canonical_audio_mime(mime) == mime


class TestSniffMimeIsUnchanged:
    """Audio stays "no signature" there: an upload that passes keeps passing."""

    @pytest.mark.parametrize("name", SAMPLES)
    def test_audio_is_still_none(self, name: str) -> None:
        assert sniff_mime(bytes.fromhex(SAMPLES[name][0])) is None

    def test_the_two_sets_do_not_overlap(self) -> None:
        assert SNIFFABLE_MIMETYPES.isdisjoint(SNIFFABLE_AUDIO_MIMETYPES)
