"""CPF and CNPJ in the punctuated form a person reads."""

from __future__ import annotations

from tempest_common.br.regex import normalize_cpf_cnpj


def punctuate_document(document: str) -> str:
    """Punctuate a canonical CPF or CNPJ, by length and without validating it.

    Args:
        document (str): 11 characters for a CPF, 14 for a CNPJ.

    Returns:
        str: ``000.000.000-00``, ``00.000.000/0000-00``, or ``document``
        unchanged when it has any other length.
    """
    if len(document) == 11:
        return f"{document[:3]}.{document[3:6]}.{document[6:9]}-{document[9:]}"
    if len(document) == 14:
        root = f"{document[:2]}.{document[2:5]}.{document[5:8]}"
        return f"{root}/{document[8:12]}-{document[12:]}"
    return document


def format_cpf_cnpj(value: str) -> str:
    """Validate a CPF or CNPJ and return it punctuated.

    Args:
        value (str): The document, masked or not.

    Returns:
        str: ``000.000.000-00`` or ``00.000.000/0000-00``.

    Raises:
        ValueError: If ``value`` is not a valid CPF nor CNPJ.
    """
    return punctuate_document(normalize_cpf_cnpj(value))


__all__: list[str] = [
    "format_cpf_cnpj",
    "punctuate_document",
]
