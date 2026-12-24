"""Redaction of Brazilian personal data: CPF, CNPJ and phone numbers.

:class:`~tempest_common.redaction.RedactionPolicy` hides e-mails,
tokens and ``key=value`` secrets. A CPF has no key and no prefix, and a bare
one is eleven digits like many other numbers, so it needs check-digit
validation, which a plain text pattern cannot do.
:class:`BrazilianRedactionPolicy` adds that pass on top of the policy.
"""

from __future__ import annotations

import re
from typing import Final

from tempest_common.br.regex import is_valid_cnpj, is_valid_cpf
from tempest_common.redaction import RedactionPolicy

_CNPJ_CANDIDATE: Final[re.Pattern[str]] = re.compile(
    r"(?<![0-9A-Za-z])"
    r"[0-9A-Z]{2}[.\s]?[0-9A-Z]{3}[.\s]?[0-9A-Z]{3}[/\s]?[0-9A-Z]{4}[-.\s]?\d{2}"
    r"(?![0-9A-Za-z])"
)
"""A CNPJ written any way, the alphanumeric format of 2026 included."""

_CNPJ_ANY_CASE_CANDIDATE: Final[re.Pattern[str]] = re.compile(
    r"(?<![0-9A-Za-z])"
    r"[0-9A-Za-z]{2}\.?[0-9A-Za-z]{3}\.?[0-9A-Za-z]{3}/?[0-9A-Za-z]{4}-?[0-9]{2}"
    r"(?![0-9A-Za-z])"
)
"""The same with lower-case letters, which is also what ordinary text is.

No spaces between the groups, and a match counts only with valid check
digits, so ``to the api/user 42`` stays.
"""

_CPF_CANDIDATE: Final[re.Pattern[str]] = re.compile(
    r"(?<!\d)\d{3}[.\s]?\d{3}[.\s]?\d{3}[-.\s]?\d{2}(?!\d)"
)
"""A CPF written any way."""

_CPF_MASKED: Final[re.Pattern[str]] = re.compile(
    r"\d{3}\.\d{3}\.\d{3}-?\d{2}|\d{3}\.?\d{3}\.?\d{3}-\d{2}"
)
"""A CPF whose punctuation says what it is, whatever its check digits."""

_CNPJ_MASKED: Final[re.Pattern[str]] = re.compile(r".*/.*|.*\..*-.*")
"""A CNPJ candidate with a ``/``, or with both ``.`` and ``-``."""

_DDD: Final[str] = r"[1-9][1-9]"
"""A Brazilian area code; none contains a zero."""

_PHONE_CANDIDATES: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(
        rf"(?<![\w+])\+?55[\s.-]*(?:\(\s*0?{_DDD}\s*\)|0?{_DDD})[\s.-]*"
        r"(?:9[\s.-]?)?[2-9]\d{3}[\s.-]?\d{4}(?!\d)"
    ),
    re.compile(
        rf"(?<!\d)\(\s*0?{_DDD}\s*\)[\s.-]*(?:9[\s.-]?)?[2-9]\d{{3}}[\s.-]?\d{{4}}(?!\d)"
    ),
    re.compile(
        rf"(?<![\d.-])0?{_DDD}[\s.-]+(?:9[\s.-]?\d{{4}}|[2-9]\d{{3}})-\d{{4}}(?!\d)"
    ),
    re.compile(
        rf"(?<![\d.-])0?{_DDD}[\s.]+(?:9[\s.]?\d{{4}}|[2-5]\d{{3}})[\s.]?\d{{4}}(?!\d)"
    ),
    re.compile(rf"(?<!\d)0?{_DDD}(?:9\d{{4}}|[2-5]\d{{3}})\d{{4}}(?!\d)"),
    re.compile(r"(?<![\d-])9\d{4}-\d{4}(?![\d-])"),
    re.compile(r"(?<![\d-])(?!(?:19|20)\d{2}-(?:19|20)\d{2})[2-5]\d{3}-\d{4}(?![\d-])"),
)
"""Phone numbers, from the most to the least explicit spelling."""


class BrazilianRedactionPolicy(RedactionPolicy):
    """A :class:`RedactionPolicy` that also hides CPF, CNPJ and phone numbers.

    Takes the same arguments, and applies the Brazilian pass after the
    policy's own patterns, to every string it redacts.

    What is hidden:

    * a punctuated CPF or CNPJ (``529.982.247-25``, ``11.222.333/0001-81``),
      valid check digits or not;
    * a CPF or CNPJ without punctuation only when its check digits are
      valid, so an order number of 11 digits stays. The alphanumeric CNPJ
      is included;
    * an alphanumeric CNPJ typed in lower case, punctuated or not, when its
      check digits are valid;
    * a phone with or without ``+55``, area code, parentheses, spaces or
      hyphen. Without an area code it needs the hyphen (``99999-8888``).

    A ten- or eleven-digit number that has the shape of an area code plus a
    phone is hidden too, whatever it really is: the policy cannot tell them
    apart. A person's name is not recognized by any pattern.

    Example:
        >>> BrazilianRedactionPolicy().redact_text("refund of 529.982.247-25")
        'refund of [REDACTED]'
    """

    def redact_text(self, text: str) -> str:
        """Redact the policy's matches, then documents and phones.

        Args:
            text (str): Any free text.

        Returns:
            str: The text with every match replaced by ``replacement``.
        """
        text = RedactionPolicy.redact_text(self, text)
        text = _CNPJ_CANDIDATE.sub(self._replace_cnpj, text)
        text = _CNPJ_ANY_CASE_CANDIDATE.sub(self._replace_any_case_cnpj, text)
        text = _CPF_CANDIDATE.sub(self._replace_cpf, text)
        for pattern in _PHONE_CANDIDATES:
            text = pattern.sub(lambda _match: self.replacement, text)
        return text

    def _replace_cnpj(self, match: re.Match[str]) -> str:
        """Redact a CNPJ candidate that is punctuated or checks out.

        Args:
            match (re.Match[str]): The candidate.

        Returns:
            str: ``replacement``, or the candidate unchanged.
        """
        value = match[0]
        if _CNPJ_MASKED.fullmatch(value) or is_valid_cnpj(
            re.sub(r"[./\s-]", "", value)
        ):
            return self.replacement
        return value

    def _replace_any_case_cnpj(self, match: re.Match[str]) -> str:
        """Redact a CNPJ candidate, lower case allowed, that checks out.

        Args:
            match (re.Match[str]): The candidate.

        Returns:
            str: ``replacement``, or the candidate unchanged.
        """
        return self.replacement if is_valid_cnpj(match[0]) else match[0]

    def _replace_cpf(self, match: re.Match[str]) -> str:
        """Redact a CPF candidate that is punctuated or checks out.

        Args:
            match (re.Match[str]): The candidate.

        Returns:
            str: ``replacement``, or the candidate unchanged.
        """
        value = match[0]
        if _CPF_MASKED.fullmatch(value) or is_valid_cpf(re.sub(r"[.\s-]", "", value)):
            return self.replacement
        return value


__all__: list[str] = [
    "BrazilianRedactionPolicy",
]
