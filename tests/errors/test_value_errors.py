"""The BR validators raise :class:`ValidationValueError` with a stable code.

Ported from ``tempest-fastapi-sdk``'s ``tests/exceptions/test_value_error_codes.py``.
The halves that go through the SDK's exception handler and message catalog
(``TestClient``, ``Accept-Language``) stay in the SDK; what lives here is the
attribute that handler reads.
"""

from __future__ import annotations

from typing import Annotated

import pytest
from pydantic import AfterValidator, BaseModel, ValidationError

from tempest_common.br import (
    CEPField,
    CNPJField,
    CPFField,
    CPFOrCNPJField,
    MobilePhoneBRField,
    PhoneBRField,
    UFField,
    normalize_city,
    normalize_pix_key,
    normalize_uf,
)
from tempest_common.errors import ValidationValueError


def _reject(_value: str) -> str:
    """Reject with a plain ``ValueError``, the way a consumer would.

    Args:
        _value (str): The submitted value, unused.

    Returns:
        str: Never -- always raises.

    Raises:
        ValueError: Always.
    """
    raise ValueError("consumer rule failed")


class Body(BaseModel):
    """Every BR-typed field, each optional so one test hits one."""

    cpf: CPFField | None = None
    cnpj: CNPJField | None = None
    doc: CPFOrCNPJField | None = None
    cep: CEPField | None = None
    phone: PhoneBRField | None = None
    mobile: MobilePhoneBRField | None = None
    uf: UFField | None = None
    custom: Annotated[str, AfterValidator(_reject)] | None = None


class TestCodesReachTheError:
    """The attribute a validation handler reads from ``ctx["error"]``."""

    @pytest.mark.parametrize(
        ("field", "value", "code"),
        [
            ("cpf", "123", "INVALID_CPF"),
            ("cnpj", "123", "INVALID_CNPJ"),
            ("doc", "123", "INVALID_CPF_CNPJ"),
            ("cep", "1", "INVALID_CEP"),
            ("phone", "1", "INVALID_PHONE_BR"),
            ("mobile", "1133334444", "INVALID_MOBILE_PHONE_BR"),
            ("uf", "ZZ", "INVALID_UF"),
        ],
    )
    def test_each_validator_names_its_code(
        self,
        field: str,
        value: str,
        code: str,
    ) -> None:
        with pytest.raises(ValidationError) as raised:
            Body.model_validate({field: value})

        inner = raised.value.errors()[0]["ctx"]["error"]
        assert isinstance(inner, ValidationValueError)
        assert inner.code == code

    def test_english_phrase_is_preserved_as_str(self) -> None:
        """``str(exc)`` is what pydantic's own ``msg`` renders."""
        with pytest.raises(ValidationError) as raised:
            Body(doc="123")

        assert raised.value.errors()[0]["msg"] == "Value error, invalid CPF/CNPJ"

    def test_consumer_value_error_carries_no_code(self) -> None:
        """A plain ``ValueError`` from a consumer validator is left alone."""
        with pytest.raises(ValidationError) as raised:
            Body(custom="x")

        inner = raised.value.errors()[0]["ctx"]["error"]
        assert not isinstance(inner, ValidationValueError)
        assert not hasattr(inner, "code")


class TestRaisedByHelpers:
    """The non-field helpers raise the same class."""

    def test_normalize_uf_raises_with_a_code(self) -> None:
        with pytest.raises(ValidationValueError) as raised:
            normalize_uf("ZZ")

        assert raised.value.code == "INVALID_UF"
        assert raised.value.params == {"value": "ZZ"}

    def test_normalize_city_raises_with_a_code(self) -> None:
        with pytest.raises(ValidationValueError) as raised:
            normalize_city("SP", "Cidade Que Nao Existe")

        assert raised.value.code == "UNKNOWN_CITY"
        assert raised.value.params["uf"] == "SP"

    def test_pix_key_raises_with_a_code(self) -> None:
        with pytest.raises(ValidationValueError) as raised:
            normalize_pix_key("not a key")

        assert raised.value.code == "INVALID_PIX_KEY"

    def test_it_is_still_a_value_error(self) -> None:
        """Existing ``except ValueError`` handlers keep catching it."""
        assert issubclass(ValidationValueError, ValueError)

    def test_params_default_to_an_empty_dict(self) -> None:
        """``params`` is always a fresh ``dict``, never ``None``."""
        error = ValidationValueError("SOME_CODE", "some phrase")

        assert error.params == {}
        assert str(error) == "some phrase"
