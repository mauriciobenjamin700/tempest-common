---
description: "CPF, CNPJ (numeric and alphanumeric), CEP, phone and PIX key validated and normalized, plus the 27 states with their municipalities, offline, for Pydantic fields."
---

# Brazil

Almost every Brazilian API takes the same fields: CPF or CNPJ, CEP (postal
code), phone, UF (state), city, PIX key. Each has a mask, check digits or a
closed list of values, and writing the regex by hand in every service is the
quickest way to accept `111.111.111-11` as a CPF.

`tempest_common.br` covers that with these modules:

- `tempest_common.br.regex`: patterns, `is_valid_*`, `normalize_*` and
  ready-made `Annotated` types for Pydantic (`CPFField`, `CEPField`,
  `PixKeyField`...).
- `tempest_common.br.cnpj`: the CNPJ check digits, numeric or alphanumeric,
  and a generator for tests.
- `tempest_common.br.redaction`: `BrazilianRedactionPolicy`, which hides CPF,
  CNPJ and phone inside free text.
- `tempest_common.br.masking`: display masks.
- `tempest_common.br.locations`: the 27 states, the IBGE regions and the
  municipalities of each UF, read from a JSON file shipped **inside the
  wheel**. No network.

Everything is exported from `tempest_common.br`.

## Complete example: validate a sign-up

```python
from pydantic import BaseModel, ValidationError

from tempest_common.br import (
    CEPField,
    CPFOrCNPJField,
    MobilePhoneBRField,
    PixKeyType,
    UFEnum,
    UFField,
    detect_pix_key_type,
    is_valid_cpf,
    normalize_city,
    parse_phone_br,
)
from tempest_common.errors import ValidationValueError


class CustomerSchema(BaseModel):
    document: CPFOrCNPJField
    cep: CEPField
    whatsapp: MobilePhoneBRField
    uf: UFField


payload: dict[str, str] = {
    "document": "529.982.247-25",
    "cep": "01310-100",
    "whatsapp": "(11) 98888-7777",
    "uf": "sp",
}
customer = CustomerSchema.model_validate(payload)
print(customer.document, customer.cep, customer.whatsapp)  # 52998224725 01310100 11988887777
print(customer.uf is UFEnum.SP)  # True

print(is_valid_cpf("111.111.111-11"))  # False
print(detect_pix_key_type("+5511988887777") is PixKeyType.PHONE)  # True
print(normalize_city("SP", "sao paulo"))  # São Paulo

phone = parse_phone_br("+55 (11) 98888-7777")
assert phone is not None
print(phone.e164, phone.is_mobile)  # +5511988887777 True

try:
    CustomerSchema.model_validate({**payload, "document": "123"})
except ValidationError as exc:
    error = exc.errors()[0]["ctx"]["error"]
    assert isinstance(error, ValidationValueError)
    print(error.code, str(error))  # INVALID_CPF_CNPJ invalid CPF/CNPJ
```

What happened:

1. Each field accepted the masked form and kept the canonical one, without
   punctuation. That is what goes to the database.
2. `UFField` accepts `"sp"` and returns `UFEnum.SP`.
3. `MobilePhoneBRField` refuses landlines: the question every WhatsApp or SMS
   delivery needs answered, and `is_valid_phone_br` alone does not answer it.
4. The error inside the `ValidationError` is a
   [`ValidationValueError`](errors.md) with a stable `code`, so whoever
   handles it translates by code, not by English phrase.

!!! tip "Input arrives as a payload"
    The example uses `model_validate` with a `dict` because that is how the
    data arrives (JSON, form). Passing `uf="sp"` straight to the constructor
    works at runtime, but mypy with the Pydantic plugin (`init_typed = true`)
    refuses it, because the field is typed as `UFEnum`.

## Alphanumeric CNPJ

Since July 2026 Receita Federal (the Brazilian tax authority) issues CNPJs
with letters in the first twelve positions (IN RFB 2.229/2024). The length,
the mask and the two check digits stay, and a digits-only CNPJ is still valid.
Every function, field and PIX key here accepts both formats:

```python
import random

from tempest_common.br import (
    PixKeyType,
    cnpj_check_digits,
    detect_pix_key_type,
    generate_cnpj,
    is_valid_cnpj,
    normalize_cpf_cnpj,
    normalize_pix_key,
)

print(is_valid_cnpj("12.ABC.345/01DE-35"))  # True
print(normalize_cpf_cnpj("12.abc.345/01de-35"))  # 12ABC34501DE35
print(normalize_cpf_cnpj("11.222.333/0001-81"))  # 11222333000181
print(detect_pix_key_type("12ABC34501DE35") is PixKeyType.CNPJ)  # True
print(normalize_pix_key("12.ABC.345/01DE-35"))  # 12ABC34501DE35

print(cnpj_check_digits("12ABC34501DE"))  # 35
print(is_valid_cnpj(generate_cnpj()))  # True
print(generate_cnpj(alphanumeric=True, rng=random.Random(7)))  # B5N2JD2I1F2326
```

`cnpj_check_digits` follows Receita's
[check-digit manual](https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/documentos-tecnicos/cnpj/manual-dv-cnpj.pdf):
modulo 11, each character worth its ASCII code minus 48. The
`12.ABC.345/01DE-35` in the example is the one the manual itself works out.

!!! warning "What changes in your code"
    - The CNPJ column has to be **text**: 14 characters, not an integer.
    - `only_digits` on an alphanumeric CNPJ throws the letters away and
      returns another number. Use `normalize_cnpj` or `normalize_cpf_cnpj`.
    - Telling CPF from CNPJ by counting digits stops working. Compare the
      length of the **normalized** value: 11 is a CPF, 14 a CNPJ.

!!! info "Lower case"
    The official grammar is upper case, and that is what `CNPJ_PATTERN`
    describes. `is_valid_cnpj` and the `normalize_*` read lower case as a
    typing slip, the way they read the mask, and return upper case.

`generate_cnpj` does not consult Receita: the number has correct check digits
and may belong to a real company. It is for tests and seed data.

## Hide documents and phones in free text

`BrazilianRedactionPolicy` is a [`RedactionPolicy`](redaction.md) that also
hides CPF, CNPJ and phone numbers. It takes the same arguments and fits
wherever a policy goes: `RedactionFilter`, `configure_logging`,
`make_sentry_before_send`.

```python
from tempest_common.br import BrazilianRedactionPolicy

policy = BrazilianRedactionPolicy()
print(policy.redact_text("refund of 529.982.247-25"))  # refund of [REDACTED]
print(policy.redact_text("invoice from 12ABC34501DE35"))  # invoice from [REDACTED]
print(policy.redact_text("call (86) 99999-8888"))  # call [REDACTED]
print(policy.redact_text("order 12345678901"))  # order 12345678901
```

A punctuated document always goes; without punctuation, only when the check
digits are right, so an 11-digit order number stays in the log. A number
shaped like an area code plus a phone goes, whatever it is. A person's name is
not recognized by any pattern.

## States, regions and municipalities

```python
from tempest_common.br import (
    RegionEnum,
    city_choices,
    get_state,
    is_valid_city,
    states_by_region,
    uf_choices,
)

state = get_state("pi")
print(state.name, state.region.value, len(state.cities))  # Piauí Nordeste 224
print([s.uf.value for s in states_by_region(RegionEnum.SOUTH)])  # ['PR', 'RS', 'SC']
print(is_valid_city("PI", "teresina"))  # True
print(uf_choices()[0].model_dump())  # {'value': 'AC', 'label': 'Acre'}
print(city_choices("AC")[0].model_dump())  # {'value': 'Acrelândia', 'label': 'Acrelândia'}
```

| Function | What it does |
| --- | --- |
| `list_states` / `get_state` | the 27 states, or one, with name, region and cities |
| `states_by_region` | the states of a `RegionEnum` |
| `cities_by_uf` | the city names of a UF, sorted |
| `is_valid_city` / `normalize_city` | checks the city ignoring accents and case, and returns the official spelling |
| `uf_choices` / `region_choices` / `city_choices` | `value`/`label` lists ready for a `<select>` |

The JSON is read once, on the first call, and cached
(`functools.lru_cache`) for the rest of the process.

## Every piece

| Piece | What it does |
| --- | --- |
| `CPF_PATTERN`, `CNPJ_PATTERN`, `CEP_PATTERN`, `PHONE_BR_PATTERN` | format regex, masked or not |
| `is_valid_cpf`, `is_valid_cnpj`, `is_valid_cpf_cnpj` | format **and** check digits |
| `is_valid_phone_br`, `is_valid_mobile_phone_br`, `parse_phone_br` | phone, mobile, and the number split into area code, number and E.164 |
| `detect_pix_key_type`, `is_valid_pix_key`, `normalize_pix_key` | PIX key (CPF, CNPJ, e-mail, phone or random) |
| `cnpj_check_digits`, `generate_cnpj` | the two digits of a 12-position base, and a valid CNPJ for tests |
| `mask_pix_key` | the first two and last two characters of a PIX key, for a log line |
| `only_digits` and the `normalize_*` | strip the mask; the `normalize_*` raise `ValidationValueError` on an invalid value |
| `CPFField`, `CNPJField`, `CPFOrCNPJField`, `CEPField`, `PhoneBRField`, `MobilePhoneBRField`, `PixKeyField`, `UFField`, `CityNameField` | `Annotated` types for Pydantic fields |

!!! info "In tempest-fastapi-sdk"
    The same names are exported from `tempest_fastapi_sdk.utils`. There, the
    SDK's validation handler translates the error `code` to PT-BR or EN-US
    according to `Accept-Language`.

## Recap

- Use the `*Field` types in the schema and store the canonical value.
- A CNPJ is 14 characters of text, with or without letters.
- `normalize_*` raises `ValidationValueError`, which is a `ValueError`.
- Personal data in free text: `BrazilianRedactionPolicy`.
- The municipality dataset ships in the wheel; no network call.
