"""Brazilian identity, contact and location fields.

:mod:`tempest_common.br.regex` validates and normalizes CPF, CNPJ, CEP, phone
numbers and PIX keys, and ships the matching pydantic ``Annotated`` field
types; a CNPJ is accepted in the numeric and in the alphanumeric format, whose
check digits live in :mod:`tempest_common.br.cnpj`.
:mod:`tempest_common.br.plates` does the same for vehicle plates.
:mod:`tempest_common.br.locations` answers the 27 states, their regions
and every municipality from a dataset bundled in the wheel, offline.
:class:`BrazilianRedactionPolicy` hides documents and phones inside free text;
:func:`mask_cpf_cnpj` and :func:`mask_pix_key` show the ends of one value.
Every validator raises :class:`tempest_common.errors.ValidationValueError`.
"""

from tempest_common.br.cnpj import cnpj_check_digits as cnpj_check_digits
from tempest_common.br.cnpj import generate_cnpj as generate_cnpj
from tempest_common.br.formatting import format_cpf_cnpj as format_cpf_cnpj
from tempest_common.br.locations import ChoiceBR as ChoiceBR
from tempest_common.br.locations import CityBR as CityBR
from tempest_common.br.locations import CityNameField as CityNameField
from tempest_common.br.locations import RegionEnum as RegionEnum
from tempest_common.br.locations import StateBR as StateBR
from tempest_common.br.locations import UFEnum as UFEnum
from tempest_common.br.locations import UFField as UFField
from tempest_common.br.locations import cities_by_uf as cities_by_uf
from tempest_common.br.locations import city_choices as city_choices
from tempest_common.br.locations import get_state as get_state
from tempest_common.br.locations import is_valid_city as is_valid_city
from tempest_common.br.locations import is_valid_uf as is_valid_uf
from tempest_common.br.locations import list_states as list_states
from tempest_common.br.locations import normalize_city as normalize_city
from tempest_common.br.locations import normalize_uf as normalize_uf
from tempest_common.br.locations import region_choices as region_choices
from tempest_common.br.locations import states_by_region as states_by_region
from tempest_common.br.locations import uf_choices as uf_choices
from tempest_common.br.masking import mask_cpf_cnpj as mask_cpf_cnpj
from tempest_common.br.masking import mask_pix_key as mask_pix_key
from tempest_common.br.plates import CAR_PLATE_PATTERN as CAR_PLATE_PATTERN
from tempest_common.br.plates import CarPlateField as CarPlateField
from tempest_common.br.plates import is_valid_car_plate as is_valid_car_plate
from tempest_common.br.plates import normalize_car_plate as normalize_car_plate
from tempest_common.br.redaction import (
    BrazilianRedactionPolicy as BrazilianRedactionPolicy,
)
from tempest_common.br.regex import CEP_PATTERN as CEP_PATTERN
from tempest_common.br.regex import CNPJ_PATTERN as CNPJ_PATTERN
from tempest_common.br.regex import CPF_CNPJ_PATTERN as CPF_CNPJ_PATTERN
from tempest_common.br.regex import CPF_PATTERN as CPF_PATTERN
from tempest_common.br.regex import PHONE_BR_PATTERN as PHONE_BR_PATTERN
from tempest_common.br.regex import CEPField as CEPField
from tempest_common.br.regex import CNPJField as CNPJField
from tempest_common.br.regex import CPFField as CPFField
from tempest_common.br.regex import CPFOrCNPJField as CPFOrCNPJField
from tempest_common.br.regex import MobilePhoneBRField as MobilePhoneBRField
from tempest_common.br.regex import PhoneBRField as PhoneBRField
from tempest_common.br.regex import PhoneNumberBR as PhoneNumberBR
from tempest_common.br.regex import PixKeyField as PixKeyField
from tempest_common.br.regex import PixKeyType as PixKeyType
from tempest_common.br.regex import detect_pix_key_type as detect_pix_key_type
from tempest_common.br.regex import is_valid_cep as is_valid_cep
from tempest_common.br.regex import is_valid_cnpj as is_valid_cnpj
from tempest_common.br.regex import is_valid_cpf as is_valid_cpf
from tempest_common.br.regex import is_valid_cpf_cnpj as is_valid_cpf_cnpj
from tempest_common.br.regex import is_valid_mobile_phone_br as is_valid_mobile_phone_br
from tempest_common.br.regex import is_valid_phone_br as is_valid_phone_br
from tempest_common.br.regex import is_valid_pix_key as is_valid_pix_key
from tempest_common.br.regex import normalize_cep as normalize_cep
from tempest_common.br.regex import normalize_cnpj as normalize_cnpj
from tempest_common.br.regex import normalize_cpf as normalize_cpf
from tempest_common.br.regex import normalize_cpf_cnpj as normalize_cpf_cnpj
from tempest_common.br.regex import (
    normalize_mobile_phone_br as normalize_mobile_phone_br,
)
from tempest_common.br.regex import normalize_phone_br as normalize_phone_br
from tempest_common.br.regex import normalize_pix_key as normalize_pix_key
from tempest_common.br.regex import only_digits as only_digits
from tempest_common.br.regex import parse_phone_br as parse_phone_br
from tempest_common.br.regex import validate_pix_key as validate_pix_key

__all__: list[str] = [
    "CAR_PLATE_PATTERN",
    "CEP_PATTERN",
    "CNPJ_PATTERN",
    "CPF_CNPJ_PATTERN",
    "CPF_PATTERN",
    "PHONE_BR_PATTERN",
    "BrazilianRedactionPolicy",
    "CEPField",
    "CNPJField",
    "CPFField",
    "CPFOrCNPJField",
    "CarPlateField",
    "ChoiceBR",
    "CityBR",
    "CityNameField",
    "MobilePhoneBRField",
    "PhoneBRField",
    "PhoneNumberBR",
    "PixKeyField",
    "PixKeyType",
    "RegionEnum",
    "StateBR",
    "UFEnum",
    "UFField",
    "cities_by_uf",
    "city_choices",
    "cnpj_check_digits",
    "detect_pix_key_type",
    "format_cpf_cnpj",
    "generate_cnpj",
    "get_state",
    "is_valid_car_plate",
    "is_valid_cep",
    "is_valid_city",
    "is_valid_cnpj",
    "is_valid_cpf",
    "is_valid_cpf_cnpj",
    "is_valid_mobile_phone_br",
    "is_valid_phone_br",
    "is_valid_pix_key",
    "is_valid_uf",
    "list_states",
    "mask_cpf_cnpj",
    "mask_pix_key",
    "normalize_car_plate",
    "normalize_cep",
    "normalize_city",
    "normalize_cnpj",
    "normalize_cpf",
    "normalize_cpf_cnpj",
    "normalize_mobile_phone_br",
    "normalize_phone_br",
    "normalize_pix_key",
    "normalize_uf",
    "only_digits",
    "parse_phone_br",
    "region_choices",
    "states_by_region",
    "uf_choices",
    "validate_pix_key",
]
