---
description: "mask_email, mask_person_name, mask_cpf_cnpj and mask_ip: show just enough of a piece of personal data for someone to recognize it."
---

# Display masks

A public page that checks a ticket needs the door staff to recognize the
holder, and does not need the full name. An admin listing needs to tell two
accounts apart, and does not need the whole e-mail. A mask shows enough to
recognize and hides the rest.

## Complete example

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

| Function | What stays visible |
| --- | --- |
| `mask_person_name` | first name and initials; Portuguese particles (`da`, `de`, `dos`, `e`...) are dropped |
| `mask_email` | first letter and the domain; with `mask_domain=True`, only the domain's first letter and last label |
| `mask_cpf_cnpj` | the last two groups, for the numeric and the alphanumeric CNPJ |
| `mask_ip` | the `/24` network of an IPv4 and the `/48` of an IPv6 |
| `mask_pix_key` | the first two and the last two characters |

The ones that only exist in Brazil (`mask_cpf_cnpj` and `mask_pix_key`) are
exported from `tempest_common.br`; the others from `tempest_common.redaction`.

## An unexpected value is hidden whole

`mask_email`, `mask_person_name`, `mask_cpf_cnpj` and `mask_ip` never raise
and never return a malformed value. Empty, `None` or something that is not
that kind of data becomes `***` (`DISPLAY_MASK`):

```python
from tempest_common.br import mask_cpf_cnpj
from tempest_common.redaction import mask_email, mask_ip, mask_person_name

print(mask_email("ana without at"))  # ***
print(mask_person_name("52998224725 Silva"))  # ***
print(mask_cpf_cnpj("52998224724"))  # ***
print(mask_ip(None))  # ***
print(mask_person_name("Maria"))  # M***
```

A CPF with wrong check digits is hidden too: if the value is not a document,
nobody knows what the six visible characters would be. A one-word name becomes
its initial, because it may be a nickname or a login.

When someone checks the name against a document, as at an event gate, one
initial is not enough. `keep_single_name=True` shows the word whole:

```python
from tempest_common.redaction import mask_person_name

print(mask_person_name("Maria", keep_single_name=True))  # Maria
print(mask_person_name("Maria Benedita dos Santos", keep_single_name=True))  # Maria B. S.
print(mask_person_name("52998224725", keep_single_name=True))  # ***
```

Do not use it on a field that may hold a login: it would come out whole.

## Mask or `RedactionPolicy`?

| | Mask | [`RedactionPolicy`](redaction.md) |
| --- | --- | --- |
| Input | **one value** whose kind you know | free text, a `dict`, a log record, a Sentry event |
| Output | a recognizable piece | `[REDACTED]`, nothing of the original |
| Good for | a screen, a receipt, an admin listing, a log line someone will correlate | everything that leaves the process without a person looking: logs, Sentry, alerts |
| Who decides | you, field by field | the policy, on every record |

The two live together. Mask the field you want to see in the log line and
leave the policy on for whatever slips through; it does not touch what is
already masked:

```python
from tempest_common.br import BrazilianRedactionPolicy, mask_cpf_cnpj
from tempest_common.redaction import mask_email

policy = BrazilianRedactionPolicy()
line = f"payout to {mask_email('ana@example.com')} ({mask_cpf_cnpj('52998224725')})"
print(policy.redact_text(line))  # payout to a***@example.com (***.***.247-25)
print(policy.redact_text("payout to ana@example.com"))  # payout to [REDACTED]
```

!!! warning "A mask is not anonymization"
    `Maria B. S.` in a list of ten people still identifies someone. A
    password, a token or a verification code has no safe piece to show: those
    belong to `RedactionPolicy`. To count IPs without storing them, see
    [IP anonymization](client-ip.md).

## Recap

- One known value, for a person to recognize: a mask.
- Free text, logs and Sentry: `RedactionPolicy` or
  [`BrazilianRedactionPolicy`](br.md#hide-documents-and-phones-in-free-text).
- A malformed value becomes `***`, never the original.
