---
description: "CPF, CNPJ (numérico e alfanumérico), CEP, telefone, placa de veículo e chave PIX validados e normalizados, e os 27 estados com seus municípios, offline, para campos Pydantic."
---

# Brasil

Quase toda API brasileira recebe os mesmos campos: CPF ou CNPJ, CEP,
telefone, UF, cidade, chave PIX. Cada um tem máscara, dígito verificador ou
lista fechada de valores, e escrever a regex à mão em cada serviço é o jeito
mais rápido de aceitar `111.111.111-11` como CPF.

`tempest_common.br` resolve isso com estes módulos:

- `tempest_common.br.regex`: padrões, `is_valid_*`, `normalize_*` e os tipos
  `Annotated` prontos para o Pydantic (`CPFField`, `CEPField`, `PixKeyField`...).
- `tempest_common.br.cnpj`: o dígito verificador do CNPJ, numérico ou
  alfanumérico, e um gerador para teste.
- `tempest_common.br.formatting`: CPF e CNPJ com pontuação, para mostrar.
- `tempest_common.br.plates`: placa de veículo, antiga e Mercosul.
- `tempest_common.br.redaction`: `BrazilianRedactionPolicy`, que esconde CPF,
  CNPJ e telefone no meio de um texto livre.
- `tempest_common.br.masking`: máscaras de exibição.
- `tempest_common.br.locations`: os 27 estados, as regiões do IBGE e os
  municípios de cada UF, lidos de um JSON que vai **dentro da wheel**. Nada
  de rede.

Tudo sai de `tempest_common.br`.

## Exemplo completo: validar um cadastro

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

O que aconteceu:

1. Cada campo aceitou a forma com máscara e guardou a forma canônica, sem
   pontuação. É ela que vai para o banco.
2. `UFField` aceita `"sp"` e entrega `UFEnum.SP`.
3. `MobilePhoneBRField` recusa fixo: é a pergunta que todo envio de WhatsApp
   ou SMS precisa responder, e `is_valid_phone_br` sozinho não responde.
4. O erro dentro do `ValidationError` é um
   [`ValidationValueError`](errors.md) com `code` estável, então quem trata o
   erro traduz pelo código, não pela frase em inglês.

!!! tip "Entrada vem como payload"
    O exemplo usa `model_validate` com um `dict` porque é assim que o dado
    chega (JSON, formulário). Passar `uf="sp"` direto no construtor funciona
    em runtime, mas o mypy com o plugin do Pydantic (`init_typed = true`)
    recusa, porque o campo é tipado como `UFEnum`.

## CNPJ alfanumérico

Desde julho de 2026 a Receita Federal emite CNPJ com letras nas doze
primeiras posições (IN RFB 2.229/2024). O tamanho, a máscara e os dois
dígitos verificadores continuam, e o CNPJ só numérico segue valendo. Toda
função, campo e chave PIX daqui aceita os dois formatos:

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

`cnpj_check_digits` segue o
[manual de cálculo do DV](https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/documentos-tecnicos/cnpj/manual-dv-cnpj.pdf)
da Receita: módulo 11, com cada caractere valendo o código ASCII menos 48. O
`12.ABC.345/01DE-35` do exemplo é o que o próprio manual calcula.

!!! warning "O que muda no seu código"
    - A coluna do CNPJ precisa ser **texto**: 14 caracteres, não um inteiro.
    - `only_digits` num CNPJ alfanumérico joga as letras fora e devolve outro
      número. Use `normalize_cnpj` ou `normalize_cpf_cnpj`.
    - Decidir CPF ou CNPJ contando dígitos deixa de funcionar. Compare o
      tamanho do valor **normalizado**: 11 é CPF, 14 é CNPJ.

!!! info "Letra minúscula"
    A gramática oficial é maiúscula, e é ela que `CNPJ_PATTERN` descreve.
    `is_valid_cnpj` e os `normalize_*` leem minúscula como erro de digitação,
    do mesmo jeito que leem a máscara, e devolvem maiúscula.

`generate_cnpj` não consulta a Receita: o número tem dígito verificador
correto e pode pertencer a uma empresa real. É para teste e dado de seed.

## Mostrar o documento com pontuação

`normalize_cpf_cnpj` é para guardar; `format_cpf_cnpj` é para mostrar. Os
dois validam antes e levantam `ValidationValueError`:

```python
from tempest_common.br import format_cpf_cnpj

print(format_cpf_cnpj("52998224725"))  # 529.982.247-25
print(format_cpf_cnpj("11222333000181"))  # 11.222.333/0001-81
print(format_cpf_cnpj("12ABC34501DE35"))  # 12.ABC.345/01DE-35
```

Para mostrar só um pedaço do documento, use a
[máscara de exibição](masking.md).

## Chave PIX com o tipo declarado

Onze dígitos sem `+55` podem ser telefone **e** CPF válido ao mesmo tempo:
todo CPF com o terceiro dígito `9` tem formato de celular. Sozinha, a chave
não diz qual dos dois é, então pergunte o tipo ao usuário e passe adiante:

```python
from typing import Self

from pydantic import BaseModel, model_validator

from tempest_common.br import PixKeyType, validate_pix_key

print(validate_pix_key("52998224725", PixKeyType.PHONE))  # +5552998224725
print(validate_pix_key("52998224725", PixKeyType.CPF))  # 52998224725
print(validate_pix_key("52998224725"))  # 52998224725


class WithdrawalSchema(BaseModel):
    pix_key_type: PixKeyType
    pix_key: str

    @model_validator(mode="after")
    def normalize_key(self) -> Self:
        self.pix_key = validate_pix_key(self.pix_key, self.pix_key_type)
        return self


row = WithdrawalSchema(pix_key_type=PixKeyType.PHONE, pix_key="(11) 98888-7777")
print(row.pix_key)  # +5511988887777
```

O tipo declarado vence quando o valor é válido para ele, e o telefone sai em
E.164, que é como o DICT guarda. Valor que não é daquele tipo levanta
`ValidationValueError` com o código `INVALID_PIX_KEY`. Sem tipo, vale o que
`normalize_pix_key` sempre fez: onze dígitos ambíguos são CPF.

Chave PIX de telefone é celular: um fixo com o tipo `PHONE` também é recusado
com `INVALID_PIX_KEY`, no cadastro, e não só na hora da transferência.

### Quando o engano está no tipo

A pessoa escolhe "telefone" e digita o próprio CPF. Se o terceiro dígito for
`9`, o valor também tem o formato de um celular, que pode ser de outra pessoa.
Num formulário, recuse o ambíguo e peça o `+55`:

```python
from tempest_common.br import PixKeyType, validate_pix_key
from tempest_common.errors import ValidationValueError

try:
    validate_pix_key("52998224725", PixKeyType.PHONE, ambiguous_phone="refuse")
except ValidationValueError as error:
    print(error.code)  # AMBIGUOUS_PIX_PHONE_KEY

key: str = validate_pix_key(
    "+55 52 99822-4725", PixKeyType.PHONE, ambiguous_phone="refuse"
)
print(key)  # +5552998224725
```

O valor com máscara de telefone também é recusado, porque quem a põe costuma
ser o formulário, e não a pessoa.

## Placa de veículo

```python
from tempest_common.br import is_valid_car_plate, normalize_car_plate

print(normalize_car_plate("abc1234"))  # ABC-1234
print(normalize_car_plate("abc-1d23"))  # ABC1D23
print(is_valid_car_plate("ABC12345"))  # False
```

A grafia canônica é `ABC-1234` na placa antiga e `ABC1D23` na Mercosul.
Guarde sempre a normalizada: a mesma placa digitada de dois jeitos vira o
mesmo texto na coluna. No schema, o campo é `CarPlateField`. Só o formato é
conferido, porque placa não tem dígito verificador.

## Esconder documento e telefone em texto livre

`BrazilianRedactionPolicy` é uma [`RedactionPolicy`](redaction.md) que também
esconde CPF, CNPJ e telefone. Aceita os mesmos argumentos e serve em todo
lugar que recebe uma política: `RedactionFilter`, `configure_logging`,
`make_sentry_before_send`.

```python
from tempest_common.br import BrazilianRedactionPolicy

policy = BrazilianRedactionPolicy()
print(policy.redact_text("estorno de 529.982.247-25"))  # estorno de [REDACTED]
print(policy.redact_text("NF da 12ABC34501DE35"))  # NF da [REDACTED]
print(policy.redact_text("ligar para (86) 99999-8888"))  # ligar para [REDACTED]
print(policy.redact_text("pedido 12345678901"))  # pedido 12345678901
```

Documento com pontuação some sempre; sem pontuação, só quando o dígito
verificador confere, para o número de pedido de 11 dígitos continuar no log.
Número com formato de DDD mais telefone some, seja o que for. Nome de pessoa
não é reconhecido por nenhum padrão.

## Estados, regiões e municípios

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

| Função | O que faz |
| --- | --- |
| `list_states` / `get_state` | os 27 estados, ou um, com nome, região e cidades |
| `states_by_region` | os estados de uma `RegionEnum` |
| `cities_by_uf` | os nomes das cidades de uma UF, em ordem |
| `is_valid_city` / `normalize_city` | confere a cidade sem ligar para acento e caixa, e devolve a grafia oficial |
| `uf_choices` / `region_choices` / `city_choices` | listas `value`/`label` prontas para um `<select>` |

O JSON é lido uma vez, na primeira chamada, e fica em cache
(`functools.lru_cache`) pelo resto do processo.

## Todas as peças

| Peça | O que faz |
| --- | --- |
| `CPF_PATTERN`, `CNPJ_PATTERN`, `CEP_PATTERN`, `PHONE_BR_PATTERN` | regex de formato, com ou sem máscara |
| `is_valid_cpf`, `is_valid_cnpj`, `is_valid_cpf_cnpj` | formato **e** dígito verificador |
| `is_valid_phone_br`, `is_valid_mobile_phone_br`, `parse_phone_br` | telefone, celular e o número quebrado em DDD, número e E.164 |
| `detect_pix_key_type`, `is_valid_pix_key`, `normalize_pix_key` | chave PIX (CPF, CNPJ, e-mail, telefone ou aleatória) |
| `validate_pix_key` | a chave PIX conferida contra o tipo que o usuário declarou |
| `format_cpf_cnpj` | valida e devolve com pontuação |
| `is_valid_car_plate`, `normalize_car_plate`, `CAR_PLATE_PATTERN` | placa antiga e Mercosul |
| `cnpj_check_digits`, `generate_cnpj` | os dois dígitos de uma base de 12 posições, e um CNPJ válido para teste |
| `mask_cpf_cnpj`, `mask_pix_key` | [máscara de exibição](masking.md) de documento e de chave PIX |
| `only_digits` e os `normalize_*` | tiram a máscara; os `normalize_*` levantam `ValidationValueError` quando o valor é inválido |
| `CPFField`, `CNPJField`, `CPFOrCNPJField`, `CEPField`, `PhoneBRField`, `MobilePhoneBRField`, `PixKeyField`, `CarPlateField`, `UFField`, `CityNameField` | tipos `Annotated` para campo Pydantic |

!!! info "No tempest-fastapi-sdk"
    Os mesmos nomes saem de `tempest_fastapi_sdk.utils`. Lá, o handler de
    validação do SDK traduz o `code` do erro para PT-BR ou EN-US conforme o
    `Accept-Language`.

## Recapitulando

- Use os tipos `*Field` no schema e guarde o valor canônico.
- CNPJ é texto de 14 caracteres, com ou sem letras.
- Chave PIX digitada pelo usuário: pergunte o tipo e use `validate_pix_key`.
- `normalize_*` levanta `ValidationValueError`, que é um `ValueError`.
- Dado pessoal em texto livre: `BrazilianRedactionPolicy`.
- O dataset de municípios vai na wheel; nenhuma chamada de rede.
