---
description: "Segredos: comparação em tempo constante, tokens opacos guardados só como hash, e TOTP com QR code de provisionamento (extra [totp])."
---

# Segurança

Três peças para lidar com segredo que vai e volta do usuário:

- `constant_time_equal` compara o que o cliente mandou com o segredo
  esperado em tempo constante.
- Os tokens opacos (`generate_opaque_token` e companhia) servem para link de
  redefinição de senha, verificação de e-mail, convite: o texto vai para o
  usuário uma vez, e o banco guarda só o SHA-256.
- `TOTPHelper` gera e confere os códigos de 6 dígitos de um app autenticador
  (RFC 6238), e `provisioning_qr_terminal`/`provisioning_qr_data_uri`
  desenham o QR code que o app lê.

O mesmo subpacote traz [senhas](passwords.md), [JWT](jwt.md),
[URLs assinadas](signed-urls.md), [ids assinados](signed-ids.md), a
[assinatura de webhook](webhooks.md) e o [limite de tentativas](throttle.md),
cada um com a sua página.

## Instalação

A comparação e os tokens são só biblioteca padrão. O TOTP precisa do extra
`[totp]` (`pyotp` e `segno`):

```bash
uv add "tempest-common[totp]"
```

Sem o extra, `import tempest_common.security` funciona; o `ImportError`, com
o nome do extra, só aparece na primeira chamada que precisa dele.

## Exemplo completo

```python
import pyotp

from tempest_common.security import (
    TOTPHelper,
    constant_time_equal,
    generate_opaque_token,
    provisioning_qr_data_uri,
    verify_opaque_token,
)

print(constant_time_equal("café", "café"))  # True
print(constant_time_equal("é", "b"))  # False

plaintext, token_hash = generate_opaque_token()
print(len(token_hash))  # 64
print(verify_opaque_token(plaintext, token_hash))  # True
print(verify_opaque_token("outro-token", token_hash))  # False

totp: TOTPHelper = TOTPHelper(issuer="Tempest")
secret: str = totp.generate_secret()
print(len(secret))  # 32
uri: str = totp.provisioning_uri("JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP", "ana@example.com")
print(uri)  # otpauth://totp/Tempest:ana%40example.com?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP&issuer=Tempest
print(totp.verify(secret, pyotp.TOTP(secret).now()))  # True
print(totp.verify(secret, "12345a"))  # False
print(provisioning_qr_data_uri(uri)[:26])  # data:image/svg+xml;base64,
```

## Comparação em tempo constante

`hmac.compare_digest` só aceita dois `str` quando os dois são ASCII; com
qualquer outro caractere ele levanta `TypeError`. Um header decodificado
como latin-1 com um byte acima de `0x7f` virava um `500` no lugar de uma
recusa. `constant_time_equal` compara os bytes UTF-8 e dá a mesma resposta
que `==`, para qualquer entrada.

## Tokens opacos

1. `generate_opaque_token()` devolve `(texto, hash)`.
2. Guarde o `hash` (e uma validade); mande o `texto` para o usuário.
3. Na volta, `verify_opaque_token(texto_recebido, hash_guardado)`.

Um vazamento do banco não entrega token nenhum utilizável: só os digests.

## TOTP

- `generate_secret()` devolve 32 caracteres base32, 160 bits.
- `verify(secret, code, window=1)` aceita o passo anterior, o atual e o
  próximo (90 s) para absorver diferença de relógio. Código que não é
  exatamente seis dígitos ASCII é recusado.
- `matching_step` devolve **qual** passo de 30 s gerou o código. Guarde o
  último passo aceito e recuse código de passo igual ou anterior: é isso que
  torna o código de uso único.

!!! warning "O QR code é o segredo"
    Quem fotografa o QR code gera todos os códigos futuros. Mostre uma vez,
    não grave em log e não guarde a imagem.

## Sujeito VAPID

O Web Push assina um JWT cujo `sub` precisa ser `mailto:<e-mail>` ou
`https://<host>`. O `py_vapid` recusa qualquer outra coisa só no primeiro
envio, com a mensagem de claim ausente. `check_vapid_subject` aplica a mesma
regra onde a configuração é lida:

```python
from tempest_common.security import check_vapid_subject, is_valid_vapid_subject

print(is_valid_vapid_subject("mailto:ops@example.com"))  # True

try:
    check_vapid_subject("ops@example.com")
except ValueError as error:
    print(error)  # VAPID_SUBJECT must be 'mailto:<email>' or 'https://<host>' (got a bare e-mail; prefix it with 'mailto:')
```

Só biblioteca padrão; o padrão é o do `py_vapid` 1.9.4, conferido por teste.

## Recapitulando

- `constant_time_equal` para todo segredo que vem do cliente.
- Token opaco: o usuário recebe o texto, o banco guarda o hash.
- TOTP no extra `[totp]`; `matching_step` para uso único.
