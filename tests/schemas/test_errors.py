"""Tests for tempest_common.schemas.errors."""

from tempest_common.schemas import ErrorResponseSchema


class TestErrorResponseSchema:
    """The declared envelope matches what the handlers actually emit."""

    def test_details_defaults_to_empty_dict(self) -> None:
        """A failure with no context still validates."""
        envelope = ErrorResponseSchema(detail="boom", code="BOOM")
        assert envelope.details == {}

    def test_json_schema_documents_every_field(self) -> None:
        """Swagger/ReDoc render a description per field."""
        schema = ErrorResponseSchema.model_json_schema()
        assert set(schema["properties"]) == {"detail", "code", "details", "field"}
        assert schema["required"] == ["detail", "code"]
        assert all(
            "description" in prop and "title" in prop
            for prop in schema["properties"].values()
        )

    def test_round_trips_the_handler_body_shape(self) -> None:
        """The envelope the SDK handler writes parses back unchanged.

        The handler itself lives in ``tempest-fastapi-sdk``, whose suite runs
        it end to end; here the shape is checked without a framework.
        """
        body = (
            '{"detail": "Cannot delete a category that still has services.",'
            ' "code": "CATEGORY_IN_USE", "details": {"category_id": "abc"}}'
        )
        envelope = ErrorResponseSchema.model_validate_json(body)
        assert envelope.code == "CATEGORY_IN_USE"
        assert envelope.details == {"category_id": "abc"}
        assert envelope.field is None
