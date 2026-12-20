"""Header codecs and the upload record tests for :mod:`tempest_common.storage.tus`."""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tempest_common.storage import TusInvalidHeaderError
from tempest_common.storage.tus import (
    TUS_UPLOAD_ID_PATTERN,
    LocalTusStore,
    TusUpload,
    encode_upload_metadata,
    http_date,
    parse_upload_metadata,
    sanitize_upload_filename,
    valid_upload_id,
)


def _metadata_header(pairs: dict[str, str]) -> str:
    return ",".join(
        f"{k} {base64.b64encode(v.encode('utf-8')).decode('ascii')}"
        for k, v in pairs.items()
    )


def test_metadata_round_trips_utf8_values() -> None:
    pairs = {"filename": "nota-ação.webm", "visit_id": "v-1", "filetype": "image/jpeg"}
    header = _metadata_header(pairs)
    assert parse_upload_metadata(header) == pairs
    assert encode_upload_metadata(pairs) == header


def test_metadata_key_without_value_is_empty() -> None:
    assert parse_upload_metadata("flag,name Zm9v") == {"flag": "", "name": "foo"}


@pytest.mark.parametrize(
    "header",
    [
        "name !!!",
        "name Zm9v,name YmFy",
        "name Zm9v,,x",
        "name /w==",
        "a b c",
        "name\n Zm9v",
    ],
)
def test_malformed_metadata_is_refused(header: str) -> None:
    with pytest.raises(TusInvalidHeaderError) as caught:
        parse_upload_metadata(header)
    assert caught.value.status_code == 400
    assert caught.value.details == {"header": "Upload-Metadata"}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\ana\\foto.jpg", "foto.jpg"),
        ("nota-ação.webm", "nota-ação.webm"),
        ("a\r\nSet-Cookie: x.txt", "aSet-Cookie x.txt"),
        ("..", None),
        ("...hidden", "hidden"),
        ("", None),
        (None, None),
        ("x" * 300 + ".bin", "x" * 255),
        ("किताब.pdf", "किताब.pdf"),
        ("கடிதம்.txt", "கடிதம்.txt"),
        ("หนังสือ.pdf", "หนังสือ.pdf"),
        ("\u0301abc.pdf", "abc.pdf"),
        ("a.\u0301b", "a.b"),
        ("a\u200d\u093fb", "ab"),
    ],
)
def test_filename_is_sanitized(raw: str | None, expected: str | None) -> None:
    assert sanitize_upload_filename(raw) == expected


def test_filename_property_falls_back_to_name() -> None:
    upload = TusUpload(id="a" * 32, length=1, metadata={"name": "../x.png"})
    assert upload.filename == "x.png"


def test_record_round_trips_through_json() -> None:
    upload = TusUpload(
        id="b" * 32,
        length=10,
        offset=4,
        metadata={"filename": "ç.txt"},
        owner="42",
        expires_at=datetime(2030, 1, 1, tzinfo=UTC),
        idempotency_digest="c" * 64,
        notified=True,
    )
    assert TusUpload.from_json(upload.to_json()) == upload


def test_only_incomplete_uploads_expire() -> None:
    past = datetime.now(UTC) - timedelta(seconds=1)
    assert TusUpload(id="d" * 32, length=2, offset=1, expires_at=past).is_expired()
    assert not TusUpload(id="d" * 32, length=2, offset=2, expires_at=past).is_expired()
    assert not TusUpload(id="d" * 32, length=2, offset=1).is_expired()


def test_http_date_is_rfc9110() -> None:
    moment = datetime(2026, 6, 25, 16, 0, tzinfo=UTC)
    assert http_date(moment) == "Thu, 25 Jun 2026 16:00:00 GMT"


@pytest.mark.parametrize(
    ("candidate", "valid"),
    [
        ("A" * 32, True),
        ("a-b_c" * 4, True),
        ("../" * 8, False),
        ("a.b" * 8, False),
        ("a" * 16 + "\n", False),
        ("a" * 32 + "\n", False),
    ],
)
def test_upload_id_shape(candidate: str, valid: bool) -> None:
    assert valid_upload_id(candidate) is valid
    assert (TUS_UPLOAD_ID_PATTERN.match(candidate) is not None) is valid


def test_data_path_refuses_an_id_with_a_trailing_newline(tmp_path: Path) -> None:
    store = LocalTusStore(tmp_path)
    with pytest.raises(ValueError, match="invalid tus upload id"):
        store.data_path("a" * 16 + "\n")
