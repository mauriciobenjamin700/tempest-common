---
description: "Senhas: PasswordUtils (bcrypt, extra [password]), PasswordPolicy, check_password_policy e generate_password, que já nasce dentro da política."
---

# Senhas

Quatro peças, em `tempest_common.security`:

- `PasswordUtils` faz hash e confere senha com bcrypt, inclusive fora do
  event loop (`hash_async`, `verify_async`).
- `PasswordPolicy` guarda as três regras (tamanho mínimo, máximo em bytes,
  complexidade) e `check_password_policy` devolve a violação em vez de
  levantar, para o formulário mostrar a mensagem ao lado do campo.
- `generate_password` cria uma senha aleatória que já satisfaz a política.

## Instalação

A política e o gerador são só biblioteca padrão. O hash precisa do extra
`[password]` (`bcrypt`):

```bash
uv add "tempest-common[password]"
```

Sem o extra, `import tempest_common.security` funciona; `PasswordUtils()`
levanta `ImportError` citando `tempest-common[password]` e
`tempest-fastapi-sdk[auth]`.

## Exemplo completo

```python
from tempest_common.errors import InvalidInputError
from tempest_common.security import (
    PasswordPolicy,
    PasswordPolicyViolation,
    PasswordTooLongError,
    PasswordUtils,
    check_password_policy,
    generate_password,
)

policy: PasswordPolicy = PasswordPolicy(min_length=10, require_complexity=True)

violation: PasswordPolicyViolation | None = check_password_policy("curta", policy)
assert violation is not None
print(violation.code)  # PASSWORD_TOO_SHORT
print(violation.details)  # {'min_length': 10}
print(check_password_policy("Senha-forte-123", policy))  # None

generated: str = generate_password(min_length=10, require_complexity=True)
print(len(generated))  # 24
print(check_password_policy(generated, policy))  # None

readable: str = generate_password(min_length=12, exclude_ambiguous=True)
print(any(ch in readable for ch in "Il1O0"))  # False

passwords: PasswordUtils = PasswordUtils(rounds=4)
stored: str = passwords.hash("Senha-forte-123")
print(stored[:7])  # $2b$04$
print(passwords.verify("Senha-forte-123", stored))  # True
print(passwords.verify("outra", stored))  # False
print(passwords.dummy_verify("qualquer"))  # False

try:
    passwords.hash("é" * 37)
except PasswordTooLongError as exc:
    print(exc.code)  # VALIDATION_ERROR
    print(exc.details)  # {'max_bytes': 72, 'length_bytes': 74}
    print(isinstance(exc, InvalidInputError), isinstance(exc, ValueError))  # True True
```

## O limite de 72 bytes

O bcrypt recusa entrada acima de **72 bytes UTF-8** — bytes, não
caracteres: uma letra acentuada custa dois, um emoji quatro. `hash` confere
o tamanho antes do bcrypt e levanta `PasswordTooLongError`, uma
`InvalidInputError` (`422`) que também é `ValueError`, com `max_bytes` e
`length_bytes` em `details`. O `code` é o genérico `VALIDATION_ERROR`; o
que distingue a recusa é a chave `PASSWORD_TOO_LONG` de
`PasswordViolationCodeEnum`.

`verify`, por padrão, corta a senha em 72 bytes antes de conferir
(`truncate_legacy_bcrypt=True`): hash antigo do `passlib` ou do
`bcrypt < 5`, que cortavam calados, continua batendo. `hash` nunca corta.

## Conta inexistente custa o mesmo

No login de uma conta que não existe, chame `dummy_verify(senha)`: ele
gasta um bcrypt contra um hash descartável e devolve `False`. Sem isso, a
recusa sai antes de qualquer hash, e o tempo de resposta conta quais
e-mails estão cadastrados.

## O erro vem do `make_error`

`hash` levanta por `tempest_common.errors.make_error(PasswordTooLongError, ...)`.
Num projeto sem framework, quem chega é a própria `PasswordTooLongError`.
Uma camada web que registra a sua subclasse com `register_error_class`
recebe a dela, e o `except PasswordTooLongError` continua pegando. Veja
[Erros](errors.md).

## Recapitulando

- `check_password_policy` devolve a violação; `generate_password` nasce
  dentro da política.
- `PasswordUtils` no extra `[password]`; use as variantes `*_async` em
  código `async`.
- Acima de 72 bytes, `PasswordTooLongError` (`422`, `ValueError`).
