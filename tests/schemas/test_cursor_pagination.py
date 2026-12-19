"""Tests for the cursor and delta-sync pagination schemas.

Ported from ``tempest-fastapi-sdk``; the repository round trips
(``cursor_paginate`` over SQLAlchemy) stay in its suite.
"""

import base64
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from tempest_common.schemas import (
    BaseSchema,
    CursorPaginationFilterSchema,
    CursorPaginationSchema,
    SyncFilterSchema,
    SyncPaginationSchema,
    decode_cursor,
    encode_cursor,
)


class TestCursorEncoding:
    def test_round_trip(self) -> None:
        payload = {"value": "abc", "id": str(uuid4())}
        cursor = encode_cursor(payload)
        decoded = decode_cursor(cursor)
        assert decoded == payload

    def test_the_cursor_is_url_safe_without_padding(self) -> None:
        cursor = encode_cursor({"value": "?>?>", "id": 1})
        assert "=" not in cursor
        assert set(cursor) <= set(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        )

    def test_non_json_values_are_stringified(self) -> None:
        moment = datetime(2026, 1, 1, tzinfo=UTC)
        assert decode_cursor(encode_cursor({"value": moment})) == {
            "value": "2026-01-01 00:00:00+00:00"
        }

    def test_decode_rejects_garbage(self) -> None:
        with pytest.raises(ValueError, match="Invalid cursor"):
            decode_cursor("not-a-cursor")

    def test_decode_rejects_non_object(self) -> None:
        bogus = base64.urlsafe_b64encode(b'"string"').rstrip(b"=").decode("ascii")
        with pytest.raises(ValueError, match="Invalid cursor payload"):
            decode_cursor(bogus)


class TestCursorPaginationFilterSchema:
    def test_defaults(self) -> None:
        filt = CursorPaginationFilterSchema()
        assert filt.cursor is None
        assert filt.limit == 20
        assert filt.order_by == "created_at"
        assert filt.ascending is False

    def test_get_conditions_strips_pagination(self) -> None:
        filt = CursorPaginationFilterSchema(
            cursor="x",
            limit=5,
            order_by="title",
            ascending=True,
        )
        assert filt.get_conditions() == {}

    def test_get_pagination_conditions_keeps_only_pagination_keys(self) -> None:
        filt = CursorPaginationFilterSchema(
            cursor="x",
            limit=5,
            order_by="title",
            ascending=True,
        )
        assert filt.get_pagination_conditions() == {
            "cursor": "x",
            "limit": 5,
            "order_by": "title",
            "ascending": True,
        }


class TestCursorPaginationSchema:
    def test_envelope_round_trip(self) -> None:
        envelope = CursorPaginationSchema[CursorPaginationFilterSchema](
            items=[],
            next_cursor="abc",
            has_more=True,
            limit=10,
        )
        assert envelope.next_cursor == "abc"
        assert envelope.has_more is True


class _Row(BaseSchema):
    name: str


class TestSyncSchemas:
    def test_filter_defaults_propagate_deletions(self) -> None:
        filt = SyncFilterSchema()
        assert filt.since is None
        assert filt.cursor is None
        assert filt.limit == 50
        assert filt.include_deleted is True

    def test_filter_parses_the_watermark(self) -> None:
        filt = SyncFilterSchema.model_validate({"since": "2026-06-12T18:30:00Z"})
        assert filt.since == datetime(2026, 6, 12, 18, 30, tzinfo=UTC)

    def test_envelope_carries_the_server_time(self) -> None:
        now = datetime(2026, 6, 12, 18, 30, tzinfo=UTC)
        envelope = SyncPaginationSchema[_Row](
            items=[_Row(name="a")], limit=50, server_time=now
        )
        assert envelope.server_time == now
        assert envelope.has_more is False
        assert envelope.items[0].name == "a"
