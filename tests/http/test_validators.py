"""Conditional requests and byte ranges against RFC 9110."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from tempest_common.http import (
    ByteRange,
    RangeNotSatisfiableError,
    etag_matches,
    format_http_date,
    if_range_allows,
    is_not_modified,
    parse_http_date,
    resolve_byte_range,
    to_http_datetime,
)

MODIFIED: datetime = datetime(2026, 1, 1, 12, 0, 0, 987654, tzinfo=UTC)
MODIFIED_HEADER: str = "Thu, 01 Jan 2026 12:00:00 GMT"
ETAG: str = '"abc"'


class TestEtagMatches:
    """``If-None-Match`` uses the weak comparison."""

    @pytest.mark.parametrize(
        "header", ['"abc"', "*", ' "x", "abc" ', 'W/"abc"', '"x",W/"abc"']
    )
    def test_matches(self, header: str) -> None:
        assert etag_matches(header, ETAG) is True
        assert etag_matches(header, f"W/{ETAG}") is True

    @pytest.mark.parametrize("header", ["", '"x"', "abc", '"ABC"', ","])
    def test_does_not_match(self, header: str) -> None:
        assert etag_matches(header, ETAG) is False


class TestHttpDates:
    """One-second resolution, always UTC."""

    def test_format(self) -> None:
        assert format_http_date(MODIFIED) == MODIFIED_HEADER

    def test_a_naive_value_is_utc_and_an_aware_one_is_converted(self) -> None:
        local = MODIFIED.astimezone(timezone(timedelta(hours=-3)))
        assert to_http_datetime(local) == to_http_datetime(MODIFIED)
        assert to_http_datetime(MODIFIED.replace(tzinfo=None)) == MODIFIED.replace(
            microsecond=0
        )

    def test_parse_round_trip(self) -> None:
        assert parse_http_date(MODIFIED_HEADER) == to_http_datetime(MODIFIED)

    @pytest.mark.parametrize("value", ["", "yesterday", "2026", "\xe9"])
    def test_an_invalid_date_is_ignored(self, value: str) -> None:
        assert parse_http_date(value) is None


class TestIsNotModified:
    """``If-None-Match`` decides alone; the date only without it."""

    def test_a_matching_etag_is_304(self) -> None:
        assert is_not_modified(
            if_none_match=ETAG, if_modified_since=None, etag=ETAG, last_modified=None
        )

    def test_a_stale_etag_wins_over_a_fresh_date(self) -> None:
        assert not is_not_modified(
            if_none_match='"old"',
            if_modified_since=MODIFIED_HEADER,
            etag=ETAG,
            last_modified=MODIFIED,
        )

    def test_the_date_is_compared_in_whole_seconds(self) -> None:
        assert is_not_modified(
            if_none_match=None,
            if_modified_since=MODIFIED_HEADER,
            etag=ETAG,
            last_modified=MODIFIED,
        )
        assert not is_not_modified(
            if_none_match=None,
            if_modified_since=MODIFIED_HEADER,
            etag=ETAG,
            last_modified=MODIFIED + timedelta(seconds=1),
        )

    @pytest.mark.parametrize("since", [None, "garbage"])
    def test_without_a_usable_validator_it_is_200(self, since: str | None) -> None:
        assert not is_not_modified(
            if_none_match=None,
            if_modified_since=since,
            etag=ETAG,
            last_modified=MODIFIED,
        )


class TestIfRangeAllows:
    """The strong comparison: bytes of two versions are never stitched."""

    @pytest.mark.parametrize("header", [None, ETAG, f" {ETAG} ", MODIFIED_HEADER])
    def test_allows(self, header: str | None) -> None:
        assert if_range_allows(header, etag=ETAG, last_modified=MODIFIED) is True

    @pytest.mark.parametrize(
        "header",
        ['"old"', 'W/"abc"', "Thu, 01 Jan 2026 12:00:01 GMT", "garbage", ""],
    )
    def test_refuses(self, header: str) -> None:
        assert if_range_allows(header, etag=ETAG, last_modified=MODIFIED) is False

    def test_a_weak_etag_never_resumes(self) -> None:
        weak = 'W/"abc"'
        assert if_range_allows(weak, etag=weak, last_modified=None) is False

    def test_nothing_to_compare_with_refuses(self) -> None:
        assert if_range_allows(ETAG, etag=None, last_modified=None) is False
        assert if_range_allows(MODIFIED_HEADER, etag=None, last_modified=None) is False


class TestResolveByteRange:
    """A single range, clamped; anything else serves the whole object."""

    @pytest.mark.parametrize(
        ("header", "start", "end"),
        [
            ("bytes=0-9", 0, 9),
            ("bytes=90-", 90, 99),
            ("bytes=-10", 90, 99),
            ("bytes=90-500", 90, 99),
            ("bytes=-500", 0, 99),
            ("bytes=99-99", 99, 99),
            (" BYTES = 0 - 9 ", 0, 9),
        ],
    )
    def test_a_satisfiable_range(self, header: str, start: int, end: int) -> None:
        resolved = resolve_byte_range(header, 100)
        assert resolved == ByteRange(start=start, end=end, size=100)
        assert resolved is not None
        assert resolved.length == end - start + 1
        assert resolved.content_range() == f"bytes {start}-{end}/100"

    @pytest.mark.parametrize(
        "header",
        [
            None,
            "",
            "bytes",
            "bytes=",
            "bytes=-",
            "items=0-9",
            "bytes=0-9,20-29",
            "bytes=9-0",
            "bytes=a-b",
            "bytes=\xb2-",
            "bytes=0-\u0663",
            "bytes=-1-2",
            "bytes=5",
        ],
    )
    def test_an_ignored_header_serves_the_whole_object(self, header: str) -> None:
        assert resolve_byte_range(header, 100) is None

    @pytest.mark.parametrize("header", ["bytes=100-", "bytes=500-600", "bytes=-0"])
    def test_a_range_outside_the_object_is_416(self, header: str) -> None:
        with pytest.raises(RangeNotSatisfiableError) as caught:
            resolve_byte_range(header, 100)
        assert caught.value.size == 100
        assert caught.value.content_range() == "bytes */100"

    @pytest.mark.parametrize("header", ["bytes=0-", "bytes=-5"])
    def test_an_empty_object_satisfies_no_range(self, header: str) -> None:
        with pytest.raises(RangeNotSatisfiableError):
            resolve_byte_range(header, 0)


class TestHostileHeaders:
    """A header the client controls is ignored, never an exception.

    ``int`` refuses more than 4300 digits with ``ValueError``, and a date far
    out of range is an ``OverflowError``: both escaped, so one header turned
    a file route into a ``500``.
    """

    @pytest.mark.parametrize(
        "header",
        [
            f"bytes={'9' * 5000}-",
            f"bytes=0-{'9' * 5000}",
            f"bytes=-{'9' * 5000}",
            f"bytes={'0' * 5000}-",
        ],
        ids=["start", "end", "suffix", "zeros"],
    )
    def test_a_number_int_cannot_read_is_ignored(self, header: str) -> None:
        assert resolve_byte_range(header, 100) is None

    def test_a_large_but_readable_number_is_still_clamped(self) -> None:
        huge = "9" * 640
        assert resolve_byte_range(f"bytes=0-{huge}", 100) == ByteRange(0, 99, 100)
        with pytest.raises(RangeNotSatisfiableError):
            resolve_byte_range(f"bytes={huge}-", 100)

    @pytest.mark.parametrize(
        "value",
        [
            "Mon, 01 Jan 99999999999999999999 00:00:00 GMT",
            "Mon, 01 Jan 2020 00:00:00 +99999999999999999",
            "Fri, 31 Dec 9999 23:59:59 -2300",
        ],
        ids=["year", "offset", "past-the-last-year-in-utc"],
    )
    def test_a_date_out_of_range_is_ignored(self, value: str) -> None:
        assert parse_http_date(value) is None
        assert not is_not_modified(
            if_none_match=None,
            if_modified_since=value,
            etag=None,
            last_modified=MODIFIED,
        )
        assert not if_range_allows(value, etag=None, last_modified=MODIFIED)
