"""``ValueError`` subclass that carries a localizable code."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class ValidationValueError(ValueError):
    """A ``ValueError`` that names its catalog key.

    Pydantic files everything a field validator raises under the single
    error type ``value_error``, with the exception itself in
    ``ctx["error"]``. A catalog that localizes by error *type* therefore
    sees every BR validator of :mod:`tempest_common.br` -- ``invalid
    CPF/CNPJ``, ``invalid CEP``, ``invalid PIX key`` -- as the same
    ``value_error``, and translating them would mean matching
    **substrings** of English phrases: an unannounced coupling that
    breaks silently the day a phrase is reworded.

    Raising this instead attaches a stable ``code``. A validation
    handler (``tempest-fastapi-sdk``'s, or a Django one you write) reads
    it from ``ctx["error"]`` and resolves ``VALIDATION.<code>``, falling
    back to ``VALIDATION.value_error`` when its catalog does not know
    the code. A plain ``ValueError`` raised by a consumer's own
    validator keeps behaving exactly as before, and ``str(exc)`` stays
    the English phrase.

    Attributes:
        code (str): Catalog key suffix, ``UPPER_SNAKE`` — which is also
            what keeps it apart from pydantic's ``lower_snake`` error
            types under the same ``VALIDATION.`` namespace.
        params (dict[str, Any]): Values interpolated into the localized
            template, merged over pydantic's own ``ctx``.
    """

    def __init__(
        self,
        code: str,
        message: str,
        *,
        params: Mapping[str, Any] | None = None,
    ) -> None:
        """Initialize the error.

        Args:
            code (str): Catalog key suffix resolved under
                ``VALIDATION.``.
            message (str): The English phrase, kept as ``str(exc)`` so
                pydantic's own ``msg`` and any existing handler read the
                same text they read before.
            params (Mapping[str, Any] | None): Template values for the
                localized message.
        """
        self.code: str = code
        self.params: dict[str, Any] = dict(params or {})
        super().__init__(message)


__all__: list[str] = [
    "ValidationValueError",
]
