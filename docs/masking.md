---
description: "mask_email, mask_person_name, mask_cpf_cnpj e mask_ip: mostrar só o bastante de um dado pessoal para alguém reconhecê-lo."
---

# Máscara de exibição

Uma página pública que confere um ingresso precisa que a portaria reconheça o
titular, e não precisa do nome completo dele. Uma listagem do admin precisa
diferenciar dois cadastros, e não precisa do e-mail inteiro. A máscara mostra
o bastante para reconhecer e esconde o resto.

## Exemplo completo

```python
from tempest_common.br import mask_cpf_cnpj, mask_pix_key
from tempest_common.redaction import mask_email, mask_ip, mask_person_name

print(mask_person_name("Maria Benedita dos Santos"))  # Maria B. S.
print(mask_email("ana@example.com"))  # a***@example.com
print(mask_email("ana@example.com", mask_domain=True))  # a***@e***.com
print(mask_cpf_cnpj("52998224725"))  # ***.***.247-25
print(mask_cpf_cnpj("12.ABC.345/01DE-35"))  # **.***.***/01DE-35
print(mask_ip("203.0.113.45"))  # 203.0.113.0/24
print(mask_ip("2001:db8:1:2::1"))  # 2001:db8:1::/48
print(mask_pix_key("motorista@example.com"))  # mo***om
```

| Função | O que fica à mostra |
| --- | --- |
| `mask_person_name` | primeiro nome e iniciais; partícula (`da`, `de`, `dos`, `e`...) sai |
| `mask_email` | primeira letra e o domínio; com `mask_domain=True`, só a primeira letra e o final do domínio |
| `mask_cpf_cnpj` | os dois últimos grupos, no CNPJ numérico e no alfanumérico |
| `mask_ip` | a rede `/24` no IPv4 e `/48` no IPv6 |
| `mask_pix_key` | as duas primeiras e as duas últimas posições |

As que só existem no Brasil (`mask_cpf_cnpj` e `mask_pix_key`) saem de
`tempest_common.br`; as outras, de `tempest_common.redaction`.

## Valor que não é o esperado some inteiro

`mask_email`, `mask_person_name`, `mask_cpf_cnpj` e `mask_ip` nunca levantam
exceção e nunca devolvem um valor malformado. Vazio, `None` ou algo que não é
aquele dado vira `***` (`DISPLAY_MASK`):

```python
from tempest_common.br import mask_cpf_cnpj
from tempest_common.redaction import mask_email, mask_ip, mask_person_name

print(mask_email("ana sem arroba"))  # ***
print(mask_person_name("52998224725 Silva"))  # ***
print(mask_cpf_cnpj("52998224724"))  # ***
print(mask_ip(None))  # ***
print(mask_person_name("Maria"))  # M***
```

O CPF com dígito verificador errado também some: se o valor não é um
documento, ninguém sabe o que são os seis caracteres que ficariam à mostra.
Nome de uma palavra só vira a inicial, porque pode ser um apelido ou um login.

Quando alguém confere o nome com um documento, como na portaria de um evento,
a inicial não basta. `keep_single_name=True` mostra a palavra inteira:

```python
from tempest_common.redaction import mask_person_name

print(mask_person_name("Maria", keep_single_name=True))  # Maria
print(mask_person_name("Maria Benedita dos Santos", keep_single_name=True))  # Maria B. S.
print(mask_person_name("52998224725", keep_single_name=True))  # ***
```

Não use no campo que pode guardar um login: ele sairia inteiro.

## Máscara ou `RedactionPolicy`?

| | Máscara | [`RedactionPolicy`](redaction.md) |
| --- | --- | --- |
| Entrada | **um valor** que você sabe o que é | texto livre, `dict`, registro de log, evento do Sentry |
| Saída | um pedaço reconhecível | `[REDACTED]`, nada do original |
| Serve para | tela, recibo, listagem do admin, linha de log que alguém vai correlacionar | tudo que sai do processo sem passar por uma pessoa: log, Sentry, alerta |
| Quem decide | você, campo a campo | a política, em todo registro |

As duas convivem. Mascare o campo que você quer ver na linha de log e deixe a
política ligada para o que escapar; ela não mexe no que já está mascarado:

```python
from tempest_common.br import BrazilianRedactionPolicy, mask_cpf_cnpj
from tempest_common.redaction import mask_email

policy = BrazilianRedactionPolicy()
line = f"saque de {mask_email('ana@example.com')} ({mask_cpf_cnpj('52998224725')})"
print(policy.redact_text(line))  # saque de a***@example.com (***.***.247-25)
print(policy.redact_text("saque de ana@example.com"))  # saque de [REDACTED]
```

!!! warning "Máscara não é anonimização"
    `Maria B. S.` numa lista de dez pessoas ainda identifica alguém. Senha,
    token e código de verificação não têm pedaço seguro para mostrar: esses
    são da `RedactionPolicy`. Para contar IP sem guardá-lo, veja
    [Anonimização de IP](client-ip.md).

## Recapitulando

- Um valor conhecido, para uma pessoa reconhecer: máscara.
- Texto livre, log e Sentry: `RedactionPolicy` ou
  [`BrazilianRedactionPolicy`](br.md#esconder-documento-e-telefone-em-texto-livre).
- Valor malformado vira `***`, nunca o original.
