"""Regex patterns, validators and Pydantic types for common BR fields.

This module ships ready-to-use building blocks for the identity and
contact fields that show up in almost every Brazilian API:

* :data:`CPF_PATTERN`, :data:`CNPJ_PATTERN`, :data:`CPF_CNPJ_PATTERN`
  and :data:`PHONE_BR_PATTERN` for raw regex matching (masked or
  unmasked).
* :func:`is_valid_cpf`, :func:`is_valid_cnpj`, :func:`is_valid_cpf_cnpj`
  and :func:`is_valid_phone_br` for full validation (format + check
  digits where applicable).
* :func:`is_valid_mobile_phone_br` and :func:`parse_phone_br` for the
  question :func:`is_valid_phone_br` cannot answer -- *is this a mobile
  line?* -- which is what every WhatsApp/SMS delivery path needs.
* :func:`only_digits` and the ``normalize_*`` helpers for stripping
  masks down to the canonical representation: digits, plus the letters an
  alphanumeric CNPJ carries.
* :data:`CPFField`, :data:`CNPJField`, :data:`CPFOrCNPJField`,
  :data:`PhoneBRField` and :data:`MobilePhoneBRField` annotated types
  ready to drop into Pydantic schema fields.

A CNPJ is accepted in both formats, the numeric one and the alphanumeric one
Receita Federal issues since July 2026; :mod:`tempest_common.br.cnpj` holds the
check-digit rule and its source.
"""

import re
from typing import Annotated, Final, Literal

from pydantic import AfterValidator, BaseModel, Field

from tempest_common.br.cnpj import cnpj_check_digits, strip_cnpj_mask
from tempest_common.enums import BaseStrEnum
from tempest_common.errors import ValidationValueError

CPF_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^\d{3}\.?\d{3}\.?\d{3}-?\d{2}$",
)
"""Match a CPF in either masked (``000.000.000-00``) or raw form."""

CNPJ_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^[0-9A-Z]{2}\.?[0-9A-Z]{3}\.?[0-9A-Z]{3}/?[0-9A-Z]{4}-?[0-9]{2}$",
)
"""Match a CNPJ in either masked (``00.000.000/0000-00``) or raw form.

Twelve digits or upper-case letters plus two digits, which is the official
grammar. :func:`is_valid_cnpj` and :func:`normalize_cnpj` also read lower case.
"""

CPF_CNPJ_PATTERN: Final[re.Pattern[str]] = re.compile(
    rf"(?:{CPF_PATTERN.pattern[1:-1]})|(?:{CNPJ_PATTERN.pattern[1:-1]})",
)
"""Match either a CPF or a CNPJ (masked or raw)."""

PHONE_BR_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^(?:\+?55\s?)?(?:\(?\d{2}\)?\s?)?9?\d{4}[-\s]?\d{4}$",
)
"""Match a BR phone number with optional ``+55``, DDD, mask or 9th digit."""

_COUNTRY_CODE_BR: Final[str] = "55"
"""Brazil's E.164 country code, optional in every helper below."""

_MOBILE_DIGITS: Final[int] = 9
"""Length of a BR mobile subscriber number since the 2016 9th-digit rollout."""

_LANDLINE_PREFIXES: Final[frozenset[str]] = frozenset("2345")
"""First digits ANATEL assigns to landline subscriber numbers."""

CEP_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^\d{5}-?\d{3}$",
)
"""Match a Brazilian CEP in either masked (``00000-000``) or raw form."""


def only_digits(value: str) -> str:
    """Strip every non-digit character from ``value``.

    Args:
        value (str): The raw input (masked CPF, phone, etc.).

    Returns:
        str: A string containing only the digits found in ``value``.
    """
    return re.sub(r"\D", "", value)


def _cpf_check_digits(digits: str) -> bool:
    """Validate the two CPF check digits.

    Args:
        digits (str): An 11-character digits-only CPF string.

    Returns:
        bool: ``True`` when both check digits are correct.
    """
    if len(digits) != 11 or len(set(digits)) == 1:
        return False
    for size in (9, 10):
        total = sum(int(digits[i]) * ((size + 1) - i) for i in range(size))
        check = (total * 10) % 11
        if check == 10:
            check = 0
        if check != int(digits[size]):
            return False
    return True


def is_valid_cpf(value: str) -> bool:
    """Check whether ``value`` is a syntactically valid CPF.

    Accepts both masked (``000.000.000-00``) and unmasked input.
    Sequences with all repeated digits (e.g. ``"11111111111"``) are
    rejected even though they pass the modulo math.

    Args:
        value (str): The CPF string to inspect.

    Returns:
        bool: ``True`` when the value matches the CPF pattern and
        has correct check digits.
    """
    if not CPF_PATTERN.fullmatch(value):
        return False
    return _cpf_check_digits(only_digits(value))


def is_valid_cnpj(value: str) -> bool:
    """Check whether ``value`` is a syntactically valid CNPJ.

    Accepts both masked (``00.000.000/0000-00``) and unmasked input, numeric
    or alphanumeric (``12.ABC.345/01DE-35``). Letters may come in lower case:
    like the mask, that is spelling, and :func:`normalize_cnpj` returns them
    in upper case. Sequences with all repeated digits are rejected.

    Args:
        value (str): The CNPJ string to inspect.

    Returns:
        bool: ``True`` when the value matches the CNPJ pattern and
        has correct check digits.
    """
    if not value.isascii() or not CNPJ_PATTERN.fullmatch(value.upper()):
        return False
    canonical = strip_cnpj_mask(value)
    if len(set(canonical)) == 1:
        return False
    return cnpj_check_digits(canonical[:12]) == canonical[12:]


def is_valid_cpf_cnpj(value: str) -> bool:
    """Check whether ``value`` is a valid CPF or CNPJ.

    Args:
        value (str): The document string to inspect.

    Returns:
        bool: ``True`` when the value passes :func:`is_valid_cpf`
        or :func:`is_valid_cnpj`.
    """
    return is_valid_cpf(value) or is_valid_cnpj(value)


def is_valid_cep(value: str) -> bool:
    """Check whether ``value`` looks like a Brazilian CEP.

    CEPs have no check digits — validation only enforces the
    eight-digit shape (with or without the canonical ``00000-000``
    mask). Use the official Correios API for existence checks.

    Args:
        value (str): The CEP string to inspect.

    Returns:
        bool: ``True`` when the value matches the CEP pattern.
    """
    return CEP_PATTERN.fullmatch(value) is not None


def is_valid_phone_br(value: str) -> bool:
    """Check whether ``value`` looks like a Brazilian phone number.

    Accepts optional ``+55`` country code, optional DDD parentheses
    and an optional 9th digit for mobile numbers. After stripping
    non-digits the remaining length must be 10 (landline) or 11
    (mobile), with an optional leading ``55`` country code.

    Args:
        value (str): The phone string to inspect.

    Returns:
        bool: ``True`` when the value matches a BR phone shape.
    """
    if not PHONE_BR_PATTERN.fullmatch(value):
        return False
    digits = only_digits(value)
    if digits.startswith("55") and len(digits) in (12, 13):
        digits = digits[2:]
    return len(digits) in (10, 11)


def normalize_cpf(value: str) -> str:
    """Return ``value`` as 11 digits, validating along the way.

    Args:
        value (str): The CPF string (masked or unmasked).

    Returns:
        str: The CPF stripped down to 11 digits.

    Raises:
        ValueError: If ``value`` is not a valid CPF.
    """
    if not is_valid_cpf(value):
        raise ValidationValueError("INVALID_CPF", "invalid CPF")
    return only_digits(value)


def normalize_cnpj(value: str) -> str:
    """Return ``value`` as 14 characters, validating along the way.

    Args:
        value (str): The CNPJ string (masked or unmasked).

    Returns:
        str: The CNPJ without punctuation: 14 digits, or up to 12 upper-case
        letters and digits plus the 2 check digits.

    Raises:
        ValueError: If ``value`` is not a valid CNPJ.
    """
    if not is_valid_cnpj(value):
        raise ValidationValueError("INVALID_CNPJ", "invalid CNPJ")
    return strip_cnpj_mask(value)


def normalize_cpf_cnpj(value: str) -> str:
    """Return ``value`` without its mask, validating along the way.

    Args:
        value (str): The document string (masked or unmasked).

    Returns:
        str: The 11 digits of a CPF, or the 14 characters of a CNPJ as
        :func:`normalize_cnpj` returns them.

    Raises:
        ValueError: If ``value`` is not a valid CPF nor CNPJ.
    """
    if not is_valid_cpf_cnpj(value):
        raise ValidationValueError("INVALID_CPF_CNPJ", "invalid CPF/CNPJ")
    return only_digits(value) if is_valid_cpf(value) else strip_cnpj_mask(value)


def normalize_cep(value: str) -> str:
    """Return ``value`` as 8 digits, validating along the way.

    Args:
        value (str): The CEP string (masked or unmasked).

    Returns:
        str: The CEP stripped down to 8 digits.

    Raises:
        ValueError: If ``value`` is not a valid CEP.
    """
    if not is_valid_cep(value):
        raise ValidationValueError("INVALID_CEP", "invalid CEP")
    return only_digits(value)


def normalize_phone_br(value: str) -> str:
    """Return ``value`` as digits-only with an optional ``55`` prefix.

    Args:
        value (str): The phone string (masked or unmasked).

    Returns:
        str: The phone stripped down to digits only.

    Raises:
        ValueError: If ``value`` does not look like a BR phone.
    """
    if not is_valid_phone_br(value):
        raise ValidationValueError("INVALID_PHONE_BR", "invalid BR phone")
    return only_digits(value)


class PhoneNumberBR(BaseModel):
    """A Brazilian phone number split into its parts.

    Returned by :func:`parse_phone_br`. The country code never shows up
    in :attr:`area_code` or :attr:`number`, only in :attr:`e164`, so the
    national parts compare equal whether or not the caller typed
    ``+55``.

    Attributes:
        area_code (str): The two-digit area code (DDD), e.g. ``"89"``.
        number (str): The subscriber number without the area code:
            9 digits for a mobile line, 8 for a landline.
        is_mobile (bool): Whether the line is a mobile one -- the
            question a WhatsApp/SMS delivery path actually asks.
        e164 (str): The number in E.164 form, e.g. ``"+5589912345678"``.
    """

    area_code: str = Field(description="Two-digit area code (DDD).")
    number: str = Field(
        description="Subscriber number without the area code (8 or 9 digits).",
    )
    is_mobile: bool = Field(
        description="Whether the line is mobile (9 digits starting with 9).",
    )
    e164: str = Field(description="E.164 form: +55, area code and number.")


def parse_phone_br(value: str) -> PhoneNumberBR | None:
    """Split a BR phone number into area code, subscriber number and kind.

    Stricter than :func:`is_valid_phone_br`, which checks shape and
    length only: this one also applies the ANATEL prefix rules, so an
    8-digit subscriber number that does not start with ``2``-``5``
    returns ``None`` even though :func:`is_valid_phone_br` accepts it.

    A 9-digit subscriber number needs no prefix check here: the optional
    ``9`` in :data:`PHONE_BR_PATTERN` is the only way an 11-digit number
    matches at all, so the leading ``9`` is already guaranteed by the
    time this function runs. ``test_pattern_already_forces_the_ninth_digit``
    pins that coupling.

    Args:
        value (str): The phone string, masked or unmasked, with or
            without the ``+55`` country code.

    Returns:
        PhoneNumberBR | None: The parsed number, or ``None`` when
        ``value`` is not a number Brazil assigns.
    """
    if not is_valid_phone_br(value):
        return None
    digits = only_digits(value)
    if digits.startswith(_COUNTRY_CODE_BR) and len(digits) in (12, 13):
        digits = digits[2:]
    area_code, subscriber = digits[:2], digits[2:]
    if len(subscriber) == _MOBILE_DIGITS:
        is_mobile = True
    elif subscriber[0] in _LANDLINE_PREFIXES:
        is_mobile = False
    else:
        return None
    return PhoneNumberBR(
        area_code=area_code,
        number=subscriber,
        is_mobile=is_mobile,
        e164=f"+{_COUNTRY_CODE_BR}{area_code}{subscriber}",
    )


def is_valid_mobile_phone_br(value: str) -> bool:
    """Check whether ``value`` is a Brazilian **mobile** number.

    Use this instead of :func:`is_valid_phone_br` whenever the number is
    a delivery address -- WhatsApp, SMS, an OTP. A landline passes
    :func:`is_valid_phone_br` and then fails silently at delivery time,
    with no error for the user and no obvious log for the operator.

    Args:
        value (str): The phone string to inspect.

    Returns:
        bool: ``True`` when the value is a mobile line (area code plus a
        9-digit subscriber number starting with ``9``).
    """
    parsed = parse_phone_br(value)
    return parsed is not None and parsed.is_mobile


def normalize_mobile_phone_br(value: str) -> str:
    """Return a BR mobile number as the 11 digits of its national form.

    Unlike :func:`normalize_phone_br`, which keeps whatever the caller
    typed and therefore returns 10, 11, 12 or 13 digits, this one always
    returns ``DDD`` + 9-digit subscriber number: the ``+55`` country
    code is dropped, so two spellings of the same line normalize to the
    same string and compare equal in a database column. Use
    :attr:`PhoneNumberBR.e164` when the ``+55`` form is what you need.

    Args:
        value (str): The phone string (masked or unmasked).

    Returns:
        str: The mobile number as 11 digits.

    Raises:
        ValueError: If ``value`` is not a valid BR mobile number.
    """
    parsed = parse_phone_br(value)
    if parsed is None or not parsed.is_mobile:
        raise ValidationValueError(
            "INVALID_MOBILE_PHONE_BR",
            "invalid BR mobile phone",
        )
    return f"{parsed.area_code}{parsed.number}"


_PIX_KEY_MAX_LENGTH: Final[int] = 77
"""Longest PIX key accepted, in characters, after trimming whitespace.

BACEN caps an e-mail key at 77 characters, and it is the longest of the
five kinds (a masked CNPJ is 18, an E.164 phone 14, a random key 36).
Checked before any pattern runs, so validation cost stays bounded no
matter how large the submitted value is.
"""

_PIX_EMAIL_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+$",
)
"""Loose email shape for a PIX e-mail key (BACEN checks format, not MX).

The domain is dot-separated labels that cannot themselves hold a dot, so
there is exactly one way to match any input and the engine never
backtracks over the dots. It also refuses empty labels (``a@b..c``,
``a@.b``), which no mailbox has.
"""

_PIX_PHONE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^\+55\d{10,11}$",
)
"""PIX phone key in E.164: ``+55`` + DDD + 8/9-digit number."""

_PIX_RANDOM_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
)
"""PIX random key (EVP): a UUID (``8-4-4-4-12`` hex)."""


class PixKeyType(BaseStrEnum):
    """The five kinds of PIX key defined by BACEN.

    * ``CPF`` — an 11-digit CPF (individual taxpayer id).
    * ``CNPJ`` — a 14-character CNPJ (company taxpayer id), numeric or
      alphanumeric.
    * ``EMAIL`` — an e-mail address.
    * ``PHONE`` — an E.164 phone (``+55`` + DDD + number).
    * ``RANDOM`` — a random key (EVP), i.e. a UUID.
    """

    CPF = "cpf"
    CNPJ = "cnpj"
    EMAIL = "email"
    PHONE = "phone"
    RANDOM = "random"


_PIX_CNPJ_SEPARATORS: Final[re.Pattern[str]] = re.compile(r"[./\s-]")
"""What a person types between the characters of a CNPJ key."""


def _read_pix_key(value: str) -> tuple[PixKeyType, str] | None:
    """Read a PIX key: its type and its canonical form.

    The CNPJ goes before the CPF, letters included. Reading the digits first
    would take an alphanumeric CNPJ with three letters for the CPF its eleven
    digits happen to form, which is somebody else's key.

    Args:
        value (str): The raw key.

    Returns:
        tuple[PixKeyType, str] | None: The type and the canonical key, or
        ``None`` when it is not a valid key of any type.
    """
    candidate = value.strip()
    if not candidate or len(candidate) > _PIX_KEY_MAX_LENGTH:
        return None
    if "@" in candidate:
        if _PIX_EMAIL_PATTERN.match(candidate):
            return PixKeyType.EMAIL, candidate.lower()
        return None
    if candidate.startswith("+"):
        if _PIX_PHONE_PATTERN.match(candidate):
            return PixKeyType.PHONE, candidate
        return None
    if _PIX_RANDOM_PATTERN.match(candidate):
        return PixKeyType.RANDOM, candidate.lower()
    compact = _PIX_CNPJ_SEPARATORS.sub("", candidate)
    if is_valid_cnpj(compact):
        return PixKeyType.CNPJ, compact.upper()
    digits = only_digits(candidate)
    if is_valid_cpf(digits):
        return PixKeyType.CPF, digits
    if is_valid_cnpj(digits):
        return PixKeyType.CNPJ, digits
    return None


def detect_pix_key_type(value: str) -> PixKeyType | None:
    """Return the :class:`PixKeyType` a PIX key belongs to, or ``None``.

    Detection is by shape: ``@`` → e-mail, leading ``+`` → phone, UUID
    shape → random, otherwise length + check digits decide between CPF
    and CNPJ (numeric or alphanumeric).

    Args:
        value (str): The raw PIX key (masked CPF/CNPJ accepted).

    Returns:
        PixKeyType | None: The detected type, or ``None`` when ``value``
        is not a valid key of any type, including any value longer than
        77 characters once trimmed.
    """
    read = _read_pix_key(value)
    return None if read is None else read[0]


def is_valid_pix_key(value: str) -> bool:
    """Return ``True`` when ``value`` is a valid PIX key of any type.

    Args:
        value (str): The PIX key to check.

    Returns:
        bool: Whether the value is a recognizable, valid PIX key.
    """
    return detect_pix_key_type(value) is not None


def normalize_pix_key(value: str) -> str:
    """Validate a PIX key and return it in canonical form.

    Canonicalization per type: CPF → digits only; CNPJ → 14 characters
    without punctuation, letters in upper case, the format the DICT stores;
    e-mail → trimmed + lowercased; phone → the E.164 ``+55…`` string;
    random → lowercased UUID.

    Args:
        value (str): The raw PIX key.

    Returns:
        str: The normalized key.

    Raises:
        ValueError: When ``value`` is not a valid PIX key.
    """
    read = _read_pix_key(value)
    if read is None:
        raise ValidationValueError("INVALID_PIX_KEY", "invalid PIX key")
    return read[1]


def validate_pix_key(
    key: str,
    declared_type: PixKeyType | None = None,
    *,
    ambiguous_phone: Literal["accept", "refuse"] = "accept",
) -> str:
    """Validate a PIX key against the type its owner declared.

    Eleven digits without ``+55`` can be a phone and a valid CPF at once: any
    CPF whose third digit is ``9`` has the shape of a mobile number. The
    declared type settles it. Without one, such a value is a CPF, as in
    :func:`normalize_pix_key`.

    A declared phone has to be a mobile number. A PIX phone key is a mobile
    one, and a landline accepted here would only be refused by the bank, at
    the transfer.

    The declared type itself may be the mistake: a user who picks "phone" and
    types their CPF would register a number that may be somebody else's, and
    the money would go there. Pass ``ambiguous_phone="refuse"`` where a person
    types the key, and ask for the ``+55`` when the error comes. Keep the
    default where the type is known to be right, such as a key read back from
    a bank.

    Args:
        key (str): The raw PIX key.
        declared_type (PixKeyType | None): What the user said the key is.
        ambiguous_phone (Literal["accept", "refuse"]): What to do with a
            declared phone typed without the country code whose eleven digits
            are a valid CPF too, masked or not. ``"accept"`` reads the phone;
            ``"refuse"`` raises. Ignored for the other types.

    Returns:
        str: The canonical key. A declared phone comes back in E.164
        (``+55…``), whether or not the country code was typed.

    Raises:
        ValueError: When ``key`` is not valid for the declared type or, with
            no type, for any type (``INVALID_PIX_KEY``), or is an ambiguous
            phone being refused (``AMBIGUOUS_PIX_PHONE_KEY``).
    """
    if declared_type is None:
        return normalize_pix_key(key)
    if declared_type == PixKeyType.PHONE:
        phone = parse_phone_br(key.strip()) if len(key) <= _PIX_KEY_MAX_LENGTH else None
        if phone is not None and phone.is_mobile:
            if ambiguous_phone == "refuse" and is_valid_cpf(only_digits(key)):
                raise ValidationValueError(
                    "AMBIGUOUS_PIX_PHONE_KEY",
                    "PIX phone key is also a valid CPF: type it with +55",
                )
            return phone.e164
    else:
        read = _read_pix_key(key)
        if read is not None and read[0] == declared_type:
            return read[1]
    raise ValidationValueError(
        "INVALID_PIX_KEY",
        f"invalid PIX key of type {declared_type}",
    )


CPFField = Annotated[str, AfterValidator(normalize_cpf)]
"""Pydantic field type that validates and normalizes a CPF to 11 digits."""

CNPJField = Annotated[str, AfterValidator(normalize_cnpj)]
"""Pydantic field type that validates and normalizes a CNPJ to 14 characters.

Numeric and alphanumeric; a column behind it is text, not an integer.
"""

CPFOrCNPJField = Annotated[str, AfterValidator(normalize_cpf_cnpj)]
"""Pydantic field type that accepts either a CPF or a CNPJ."""

PhoneBRField = Annotated[str, AfterValidator(normalize_phone_br)]
"""Pydantic field type that validates a BR phone and normalizes to digits."""

MobilePhoneBRField = Annotated[str, AfterValidator(normalize_mobile_phone_br)]
"""Pydantic field type that accepts only a BR **mobile** number.

Rejects landlines, which :data:`PhoneBRField` accepts, and normalizes to
the 11 digits of the national form (``DDD`` + subscriber number) so the
same line always lands in the column as the same string.
"""

CEPField = Annotated[str, AfterValidator(normalize_cep)]
"""Pydantic field type that validates a Brazilian CEP, normalized to 8 digits."""

PixKeyField = Annotated[str, AfterValidator(normalize_pix_key)]
"""Pydantic field type that validates any PIX key and normalizes it.

Accepts a CPF, CNPJ, e-mail, E.164 phone (``+55…``) or random UUID key;
raises ``ValidationError`` (HTTP 422) on anything else. Use
:func:`detect_pix_key_type` when you also need to know *which* type, and
:func:`validate_pix_key` when the user declares it.
"""

__all__: list[str] = [
    "CEP_PATTERN",
    "CNPJ_PATTERN",
    "CPF_CNPJ_PATTERN",
    "CPF_PATTERN",
    "PHONE_BR_PATTERN",
    "CEPField",
    "CNPJField",
    "CPFField",
    "CPFOrCNPJField",
    "MobilePhoneBRField",
    "PhoneBRField",
    "PhoneNumberBR",
    "PixKeyField",
    "PixKeyType",
    "detect_pix_key_type",
    "is_valid_cep",
    "is_valid_cnpj",
    "is_valid_cpf",
    "is_valid_cpf_cnpj",
    "is_valid_mobile_phone_br",
    "is_valid_phone_br",
    "is_valid_pix_key",
    "normalize_cep",
    "normalize_cnpj",
    "normalize_cpf",
    "normalize_cpf_cnpj",
    "normalize_mobile_phone_br",
    "normalize_phone_br",
    "normalize_pix_key",
    "only_digits",
    "parse_phone_br",
    "validate_pix_key",
]
