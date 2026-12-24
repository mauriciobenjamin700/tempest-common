---
description: "normalize_client_ip e hash_client_ip: contar visitantes únicos sem guardar o IP, com IPv6 cortado em /64 e HMAC por finalidade."
---

# Anonimização de IP

"Quantos visitantes únicos por dia?" não precisa do IP de ninguém: precisa de
um valor que seja igual para a mesma pessoa e que não volte a ser um IP.
`hash_client_ip` devolve esse valor.

## Exemplo completo

```python
from tempest_common.redaction import hash_client_ip

secret = "a-secret-of-the-service"

morning = hash_client_ip("2001:db8:1:2:aaaa::1", secret, "visits:2026-12-24")
evening = hash_client_ip("2001:db8:1:2:bbbb::2", secret, "visits:2026-12-24")
print(morning == evening)  # True

tomorrow = hash_client_ip("2001:db8:1:2:aaaa::1", secret, "visits:2026-12-25")
print(morning == tomorrow)  # False

print(hash_client_ip("203.0.113.45", secret, "visits"))  # 9a3ede7b6440658b
print(hash_client_ip("unknown", secret, "visits"))  # None
```

O que aconteceu:

1. Os dois primeiros endereços são do mesmo `/64`. No IPv6 o aparelho escolhe
   os últimos 64 bits e troca de tempos em tempos, então o endereço inteiro
   contaria a mesma pessoa várias vezes.
2. A finalidade entra na chave do HMAC. Com a data dentro dela, o hash de
   hoje não se liga ao de amanhã, e a tabela conta visitantes por dia sem
   virar histórico de ninguém.
3. O que não é endereço devolve `None`. Decida na sua métrica o que fazer com
   ele; um hash de `"unknown"` juntaria todos os desconhecidos num visitante.

## As peças

| Peça | O que faz |
| --- | --- |
| `normalize_client_ip(ip, ipv6_prefix=64)` | IPv4 inteiro; IPv6 cortado no prefixo (`2001:db8:1:2::`) |
| `hash_client_ip(ip, secret, purpose, length=16)` | HMAC-SHA256 do endereço normalizado, em hexadecimal, de 8 a 64 caracteres |
| `mask_ip(ip)` | a rede, para mostrar numa tela: [Máscara de exibição](masking.md) |

Um IPv4 que chega embrulhado em IPv6 (`::ffff:203.0.113.45`) é lido como o
IPv4 que ele é, nas três.

!!! warning "O segredo é o que torna o hash irreversível"
    Existem 2³² endereços IPv4. Quem tem o segredo testa todos e acha o
    original. Guarde o segredo fora do banco onde ficam os hashes, e não use
    um hash sem chave (`sha256(ip)`), que qualquer um reverte do mesmo jeito.

!!! info "De onde vem o IP"
    Ler o endereço da requisição, com proxy na frente, é papel do framework.
    No `tempest-fastapi-sdk`, `get_client_ip(request, trusted_header=...)`
    devolve o texto que entra aqui.

## Recapitulando

- `hash_client_ip` para guardar; `normalize_client_ip` ainda é dado pessoal.
- Uma finalidade por uso, com a data dentro quando a contagem é por dia.
- `None` quando não há endereço.
