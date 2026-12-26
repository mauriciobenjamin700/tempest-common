"""The built-in PT-BR + EN-US messages and :func:`default_message_catalog`.

The catalog carries three sets of keys:

* the ``code`` of every error category of :mod:`tempest_common.errors`
  (``VALIDATION_ERROR``, ``NOT_FOUND``, ``UNAUTHORIZED``...), in both
  locales;
* ``VALIDATION.<pydantic error type>`` -- a Portuguese message for every
  ``pydantic_core`` error type, so a 422 is translated by error *type* and
  a new field is translated the day it is added;
* ``VALIDATION.<code>`` for the codes the
  :class:`~tempest_common.errors.ValidationValueError` of
  :mod:`tempest_common.br` carries, in both locales.

A package on top (``tempest-fastapi-sdk``) or a project extends it with
:meth:`~tempest_common.i18n.MessageCatalog.merge`.
"""

from __future__ import annotations

from tempest_common.i18n.catalog import MessageCatalog

VALIDATION_KEY_PREFIX: str = "VALIDATION."
"""Namespace for the request-validation messages in the catalog.

Kept separate from the error ``code`` keys so the two sets are
*checkable* rather than merely non-colliding: a code is ``UPPER_SNAKE``
and a pydantic error type is ``lower_snake``, which keeps them apart
today by accident and not by rule.
"""

_PYDANTIC_ERROR_TYPES_PT_BR: dict[str, str] = {
    "arguments_type": "Os argumentos devem ser uma tupla, uma lista ou um dicionário",
    "assertion_error": "Falha na asserção: {error}",
    "bool_parsing": "Deve ser um booleano válido; não foi possível interpretar o valor",
    "bool_type": "Deve ser um booleano válido",
    "bytes_invalid_encoding": (
        "Os dados devem estar em {encoding} válido: {encoding_error}"
    ),
    "bytes_too_long": "Os dados devem ter no máximo {max_length} byte(s)",
    "bytes_too_short": "Os dados devem ter no mínimo {min_length} byte(s)",
    "bytes_type": "Deve ser uma sequência de bytes válida",
    "callable_type": "Deve ser algo chamável",
    "complex_str_parsing": "Deve ser um texto de número complexo válido",
    "complex_type": (
        "Deve ser um número complexo válido, um número, ou um texto de número complexo"
        " válido"
    ),
    "counter_type": "Deve ser um Counter válido",
    "dataclass_exact_type": "Deve ser uma instância de {class_name}",
    "dataclass_type": "Deve ser um dicionário ou uma instância de {class_name}",
    "date_from_datetime_inexact": (
        "Data e hora informada onde se espera uma data deve ter a hora zerada, ou "
        "seja, ser uma data exata"
    ),
    "date_from_datetime_parsing": (
        "Deve ser uma data, ou uma data e hora, válida: {error}"
    ),
    "date_future": "A data deve estar no futuro",
    "date_parsing": "Deve ser uma data válida no formato AAAA-MM-DD: {error}",
    "date_past": "A data deve estar no passado",
    "date_type": "Deve ser uma data válida",
    "datetime_from_date_parsing": (
        "Deve ser uma data e hora, ou uma data, válida: {error}"
    ),
    "datetime_future": "Deve estar no futuro",
    "datetime_object_invalid": "Objeto de data e hora inválido: {error}",
    "datetime_parsing": "Deve ser uma data e hora válida: {error}",
    "datetime_past": "Deve estar no passado",
    "datetime_type": "Deve ser uma data e hora válida",
    "decimal_max_digits": (
        "O decimal deve ter no máximo {max_digits} dígito(s) no total"
    ),
    "decimal_max_places": (
        "O decimal deve ter no máximo {decimal_places} casa(s) decimal(is)"
    ),
    "decimal_parsing": "Deve ser um decimal válido",
    "decimal_type": (
        "O decimal deve ser um inteiro, um número, um texto ou um objeto Decimal"
    ),
    "decimal_whole_digits": (
        "O decimal deve ter no máximo {whole_digits} dígito(s) antes da vírgula"
    ),
    "default_factory_not_called": (
        "A fábrica de valor padrão usa dados validados, mas houve pelo menos um erro "
        "de validação"
    ),
    "deque_type": "Deve ser um deque válido",
    "dict_type": "Deve ser um dicionário válido",
    "ellipsis_error": "Deve ser o literal 'Ellipsis'",
    "enum": "Deve ser {expected}",
    "extra_forbidden": "Campos extras não são permitidos",
    "finite_number": "Deve ser um número finito",
    "float_parsing": (
        "Deve ser um número válido; não foi possível interpretar o texto como número"
    ),
    "float_type": "Deve ser um número válido",
    "fraction_parsing": "Deve ser uma fração válida",
    "fraction_type": (
        "A fração deve ser um inteiro, um número, um texto ou um objeto Fraction"
    ),
    "frozen_dict_type": "Deve ser um frozendict válido",
    "frozen_field": "O campo é somente leitura",
    "frozen_instance": "O objeto é somente leitura",
    "frozen_set_type": "Deve ser um frozenset válido",
    "get_attribute_error": "Erro ao extrair o atributo: {error}",
    "greater_than": "Deve ser maior que {gt}",
    "greater_than_equal": "Deve ser maior ou igual a {ge}",
    "int_from_float": (
        "Deve ser um inteiro válido; foi recebido um número com parte fracionária"
    ),
    "int_parsing": (
        "Deve ser um inteiro válido; não foi possível interpretar o texto como inteiro"
    ),
    "int_parsing_size": (
        "Não foi possível interpretar o texto como inteiro: tamanho máximo excedido"
    ),
    "int_type": "Deve ser um inteiro válido",
    "invalid_key": "As chaves devem ser textos",
    "is_instance_of": "Deve ser uma instância de {class}",
    "is_subclass_of": "Deve ser uma subclasse de {class}",
    "iterable_type": "Deve ser iterável",
    "iteration_error": "Erro ao iterar sobre o objeto: {error}",
    "json_invalid": "JSON inválido: {error}",
    "json_type": "A entrada JSON deve ser texto, bytes ou bytearray",
    "less_than": "Deve ser menor que {lt}",
    "less_than_equal": "Deve ser menor ou igual a {le}",
    "list_type": "Deve ser uma lista válida",
    "literal_error": "Deve ser {expected}",
    "mapping_type": "Deve ser um mapeamento válido: {error}",
    "missing": "Campo obrigatório",
    "missing_argument": "Argumento obrigatório ausente",
    "missing_keyword_only_argument": "Argumento nomeado obrigatório ausente",
    "missing_positional_only_argument": "Argumento posicional obrigatório ausente",
    "missing_sentinel_error": "Deve ser o sentinela 'MISSING'",
    "model_attributes_type": (
        "Deve ser um dicionário válido, ou um objeto do qual extrair os campos"
    ),
    "model_type": "Deve ser um dicionário válido ou uma instância de {class_name}",
    "multiple_argument_values": "Foram recebidos vários valores para o mesmo argumento",
    "multiple_of": "Deve ser múltiplo de {multiple_of}",
    "named_tuple_type": (
        "Deve ser uma tupla, uma lista, um dicionário ou uma instância de {class_name}"
    ),
    "needs_python_object": (
        "Não é possível verificar `{method_name}` ao validar a partir de JSON; use um "
        "validador JsonOrPython"
    ),
    "no_such_attribute": "O objeto não tem o atributo '{attribute}'",
    "none_required": "Deve ser nulo",
    "ordered_dict_type": "Deve ser um OrderedDict válido",
    "recursion_depth_exceeded": (
        "Erro de recursão: profundidade máxima de validação excedida"
    ),
    "recursion_loop": "Erro de recursão: referência cíclica detectada",
    "set_item_not_hashable": "Os itens do conjunto devem ser hasheáveis",
    "set_type": "Deve ser um conjunto válido",
    "string_not_ascii": "O texto deve conter apenas caracteres ASCII",
    "string_pattern_mismatch": "O texto deve casar com o padrão '{pattern}'",
    "string_sub_type": "Deve ser um texto, não uma instância de uma subclasse de str",
    "string_too_long": "O texto deve ter no máximo {max_length} caractere(s)",
    "string_too_short": "O texto deve ter no mínimo {min_length} caractere(s)",
    "string_type": "Deve ser um texto válido",
    "string_unicode": (
        "Deve ser um texto válido; não foi possível interpretar os dados como texto "
        "unicode"
    ),
    "time_delta_parsing": "Deve ser uma duração válida: {error}",
    "time_delta_type": "Deve ser uma duração válida",
    "time_parsing": "Deve estar em um formato de hora válido: {error}",
    "time_type": "Deve ser uma hora válida",
    "timezone_aware": "Deve incluir informação de fuso horário",
    "timezone_naive": "Não deve incluir informação de fuso horário",
    "timezone_offset": "É exigido o fuso {tz_expected}, e foi recebido {tz_actual}",
    "too_long": (
        "Deve ter no máximo {max_length} item(ns) após a validação, e tem "
        "{actual_length}"
    ),
    "too_short": (
        "Deve ter no mínimo {min_length} item(ns) após a validação, e tem "
        "{actual_length}"
    ),
    "tuple_type": "Deve ser uma tupla válida",
    "unexpected_keyword_argument": "Argumento nomeado inesperado",
    "unexpected_positional_argument": "Argumento posicional inesperado",
    "union_tag_invalid": (
        "A tag '{tag}', encontrada por {discriminator}, não corresponde a nenhuma das "
        "esperadas: {expected_tags}"
    ),
    "union_tag_not_found": (
        "Não foi possível extrair a tag usando o discriminador {discriminator}"
    ),
    "url_parsing": "Deve ser uma URL válida: {error}",
    "url_scheme": "O esquema da URL deve ser {expected_schemes}",
    "url_syntax_violation": "A URL viola as regras estritas de sintaxe: {error}",
    "url_too_long": "A URL deve ter no máximo {max_length} caractere(s)",
    "url_type": "A URL deve ser um texto ou um objeto URL",
    "uuid_parsing": "Deve ser um UUID válido: {error}",
    "uuid_type": "O UUID deve ser um texto, bytes ou um objeto UUID",
    "uuid_version": "É esperado UUID versão {expected_version}",
    "value_error": "Valor inválido: {error}",
}
"""Portuguese message for every ``pydantic_core`` error type.

Ported from pydantic-core's ``ErrorType``. The key set is the union of
``typing.get_args(pydantic_core.ErrorType)`` on the two pydantic versions
this package supports at the ends: 2.13.5 / pydantic-core 2.46.5 (the
floor, 104 types) and 2.14.4 / pydantic-core 2.50.5 (the lock, 112 types:
nine added, ``string_sub_type`` removed). ``list_all_errors()`` reports
the same sets. ``tests/i18n/test_pydantic_error_types_guard.py`` fails
when the installed pydantic declares a type this table lacks, or when the
table carries a key no supported version declares.

Only Portuguese is carried, and that asymmetry is deliberate: pydantic's
own ``msg`` **is** the English message, so the validation handler falls
back to it instead of this package keeping a copy that can drift from
upstream wording.

Every placeholder used here is one pydantic actually puts in the error's
``ctx``, checked against its ``example_context``. ``{expected_plural}``
appears in upstream templates and is **not** in ``ctx``, so a template
using it would never resolve —
:meth:`~tempest_common.i18n.MessageCatalog.resolve` answers ``None`` when a
param is missing, and the handler falls back to the English ``msg``. The
Portuguese here says ``caractere(s)`` instead.
"""

_VALUE_ERROR_MESSAGES: dict[str, dict[str, str]] = {
    "pt-BR": {
        "INVALID_CAR_PLATE": "Placa de veículo inválida",
        "INVALID_CEP": "CEP inválido",
        "INVALID_CNPJ": "CNPJ inválido",
        "INVALID_CPF": "CPF inválido",
        "INVALID_CPF_CNPJ": "CPF ou CNPJ inválido",
        "INVALID_MOBILE_PHONE_BR": "Número de celular brasileiro inválido",
        "INVALID_PHONE_BR": "Telefone brasileiro inválido",
        "INVALID_PIX_KEY": "Chave PIX inválida",
        "AMBIGUOUS_PIX_PHONE_KEY": (
            "Este número também é um CPF válido. Se for telefone, digite com +55"
        ),
        "INVALID_TIMEZONE": "Fuso horário inválido: {value}",
        "INVALID_UF": "UF inválida: {value}",
        "INVALID_VALUE": "Valor inválido",
        "UNKNOWN_CITY": "Cidade {city} não encontrada na UF {uf}",
    },
    "en-US": {
        "INVALID_CAR_PLATE": "Invalid vehicle plate",
        "INVALID_CEP": "Invalid postal code (CEP)",
        "INVALID_CNPJ": "Invalid CNPJ",
        "INVALID_CPF": "Invalid CPF",
        "INVALID_CPF_CNPJ": "Invalid CPF or CNPJ",
        "INVALID_MOBILE_PHONE_BR": "Invalid Brazilian mobile number",
        "INVALID_PHONE_BR": "Invalid Brazilian phone number",
        "INVALID_PIX_KEY": "Invalid PIX key",
        "AMBIGUOUS_PIX_PHONE_KEY": (
            "This number is also a valid CPF. If it is a phone, type it with +55"
        ),
        "INVALID_TIMEZONE": "Invalid time zone: {value}",
        "INVALID_UF": "Invalid federative unit: {value}",
        "INVALID_VALUE": "Invalid value",
        "UNKNOWN_CITY": "City {city} not found in {uf}",
    },
}
"""Messages for the codes a :class:`ValidationValueError` of this package carries.

They come from the BR validators of :mod:`tempest_common.br` and from the zone
functions of :mod:`tempest_common.utils` (``INVALID_TIMEZONE``).

Every one of these reaches pydantic as the single error type
``value_error``, with the phrase the validator wrote in
``ctx["error"]`` — so ``VALIDATION.value_error`` rendered
``Valor inválido: invalid CPF/CNPJ``, half of it in English, in an app
whose users read Portuguese. A consumer could not repair that without
matching substrings of the validators' English text.

:class:`~tempest_common.errors.ValidationValueError` carries a ``code``
instead, and the validation handler resolves it here. English is carried
too — unlike the pydantic table above, where upstream's own ``msg`` is
already the English message. Here it is not: pydantic renders
``Value error, invalid CPF/CNPJ``, prefixed and lowercase, measured on
pydantic 2.13.5.

Keys are ``UPPER_SNAKE`` and pydantic's error types are ``lower_snake``,
so both live under ``VALIDATION.`` without colliding.
"""

_BUILTIN_TRANSLATIONS: dict[str, dict[str, str]] = {
    "pt-BR": {
        "INTERNAL_SERVER_ERROR": "Erro interno do servidor",
        "NOT_FOUND": "Recurso não encontrado",
        "CONFLICT": "Conflito de recurso",
        "UNAUTHORIZED": "Não autorizado",
        "FORBIDDEN": "Acesso negado",
        "VALIDATION_ERROR": "Erro de validação",
        "TOO_MANY_REQUESTS": "Requisições em excesso",
        "FILE_TOO_LARGE": "Arquivo muito grande",
    },
    "en-US": {
        "INTERNAL_SERVER_ERROR": "Internal server error",
        "NOT_FOUND": "Resource not found",
        "CONFLICT": "Resource conflict",
        "UNAUTHORIZED": "Unauthorized",
        "FORBIDDEN": "Forbidden",
        "VALIDATION_ERROR": "Validation error",
        "TOO_MANY_REQUESTS": "Too many requests",
        "FILE_TOO_LARGE": "File too large",
    },
}
"""Every built-in key, per locale, as :func:`default_message_catalog` serves it.

The error-code keys are the default ``code`` of each category of
:mod:`tempest_common.errors`, with the strings ``tempest-fastapi-sdk``
1.3.1 ships for the same codes. ``tests/i18n/test_catalog_coverage.py``
fails when a category's code is missing from a locale.
"""

_BUILTIN_TRANSLATIONS["pt-BR"].update(
    {
        f"{VALIDATION_KEY_PREFIX}{error_type}": message
        for error_type, message in _PYDANTIC_ERROR_TYPES_PT_BR.items()
    },
)

for _locale, _messages in _VALUE_ERROR_MESSAGES.items():
    _BUILTIN_TRANSLATIONS[_locale].update(
        {
            f"{VALIDATION_KEY_PREFIX}{code}": message
            for code, message in _messages.items()
        },
    )


def default_message_catalog() -> MessageCatalog:
    """Return a catalog with the PT-BR + EN-US built-in messages.

    Keys are the ``code`` of every error category of
    :mod:`tempest_common.errors` (``NOT_FOUND``, ``CONFLICT``,
    ``UNAUTHORIZED``...) plus the ``VALIDATION.`` keys. Extend it for
    domain codes via :meth:`~tempest_common.i18n.MessageCatalog.merge`.

    Returns:
        MessageCatalog: A fresh catalog instance; :meth:`merge` returns a
        new one, so the built-in tables are never mutated.
    """
    return MessageCatalog(_BUILTIN_TRANSLATIONS)


__all__: list[str] = [
    "VALIDATION_KEY_PREFIX",
    "default_message_catalog",
]
