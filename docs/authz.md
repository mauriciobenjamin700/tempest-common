---
description: "Autorização sem framework: regras por objeto com PermissionRegistry e has_perm, e o decorador @requires com guards em qualquer camada."
---

# Autorização

Duas perguntas que um sistema de permissão responde, e que não dependem de
framework web nenhum:

- **"Este usuário pode fazer isto com este objeto?"** — apagar *este*
  pedido, editar *esta* fatura. A resposta depende da linha (dono, tenant,
  estado), não só do papel. É o `PermissionRegistry`.
- **"Esta função só roda para quem passa nestes guards?"** — um guard é uma
  função que recebe o usuário e o devolve ou recusa. É o `@requires`, que
  funciona igual numa view, num controller, num service ou numa task.

As duas peças levantam a recusa por `make_error(ForbiddenError, ...)`
([Erros](errors.md)): sem registro, sai o `ForbiddenError` daqui; com o
`tempest-fastapi-sdk`, sai o `ForbiddenException` dele, com o mesmo `code`
`FORBIDDEN`.

## Exemplo completo

```python
import asyncio
from dataclasses import dataclass, field
from typing import Any

from tempest_common.authz import (
    PermissionRegistry,
    declared_guards,
    register_user_type,
    requires,
)
from tempest_common.errors import ForbiddenError, make_error


@dataclass
class User:
    id: int
    is_admin: bool = False
    permissions: set[str] = field(default_factory=set)
    roles: set[str] = field(default_factory=set)


@dataclass
class Order:
    owner_id: int


register_user_type(User)
registry: PermissionRegistry = PermissionRegistry()


@registry.rule("order.delete")
def only_owner(user: User, order: Order | None) -> bool:
    return order is not None and order.owner_id == user.id


def has_role(user: User, meta: dict[str, Any]) -> User:
    if meta["role"] not in user.roles:
        raise make_error(ForbiddenError, f"Role required: {meta['role']}")
    return user


@requires(has_role, meta={"role": "manager"})
def close_month(month: str, user: User) -> str:
    return f"{month} closed by {user.id}"


async def main() -> None:
    ana: User = User(id=1, roles={"manager"})
    bia: User = User(id=2, permissions={"order.read"})
    order: Order = Order(owner_id=1)

    print(await registry.has_perm(ana, "order.delete", order))  # True
    print(await registry.has_perm(bia, "order.delete", order))  # False
    print(await registry.has_perm(bia, "order.read", order))  # True
    root: User = User(id=3, is_admin=True)
    print(await registry.has_perm(root, "order.delete", order))  # True

    try:
        await registry.check_permission(bia, "order.delete", order)
    except ForbiddenError as error:
        print(error.code, error.status_code, error.message)  # FORBIDDEN 403 Permission denied: order.delete

    print(close_month("2026-12", ana))  # 2026-12 closed by 1
    try:
        close_month("2026-12", bia)
    except ForbiddenError as error:
        print(error.message)  # Role required: manager
    print([guard.__name__ for guard in declared_guards(close_month)])  # ['has_role']


asyncio.run(main())
```

## Regras por objeto

`registry.rule("order.delete")` (ou `permission("order.delete")` no
`default_registry` do processo) registra um predicado `(user, obj) -> bool`,
síncrono ou `async`. A ordem de `has_perm(user, perm, obj)`:

1. `user` é `None` → `False`.
2. Superusuário (por padrão, `user.is_admin` verdadeiro) → `True`.
3. Há regra para `perm`: com `obj`, vale se **alguma** regra aprova; sem
   `obj`, vale se alguma regra aprova **ou** o conjunto estático tem `perm`.
4. Sem regra: o conjunto estático (por padrão, `user.permissions`) decide,
   e vale para todo objeto.

A chave aceita curinga no fim: `"order.*"` cobre `"order.delete"`, e
`"*"` cobre tudo. `check_permission` faz o mesmo e levanta em vez de
devolver `False`.

!!! info "Estado do processo"
    `default_registry` é um só por processo. O `tempest-fastapi-sdk`
    reexporta este mesmo objeto, então uma regra registrada por um lado vale
    para o outro. Em teste, chame `default_registry.clear()` no teardown.

## `@requires` e os guards

Um guard recebe o usuário e:

- **recusa levantando** um `TempestError` (de preferência com
  `make_error`);
- **devolve o usuário**, que passa a ser o que o próximo guard e a função
  veem (é assim que `User | None` vira `User`), ou `None` para não mexer;
- pode declarar um segundo parâmetro `meta: dict[str, Any]`, que recebe o
  `meta=` do decorador e, com `include_args=True`, os argumentos da chamada.

Erro de uso (guard que não é chamável, aridade errada, guard `async` em
função síncrona, parâmetro de usuário que não se acha) levanta
`TempestPermissionError` **na decoração**, ou seja, no import. Guard que
recusa com uma exceção fora dos tipos de recusa, ou que devolve `False` em
vez de levantar, avisa com `GuardContractWarning` na chamada.

## Qual parâmetro é o usuário

`register_user_type(User)` diz ao `@requires` que subclasses de `User` são
usuários. Com isso, ele acha o parâmetro pela anotação, com qualquer nome, e
avisa quando um guard devolve algo que não é usuário.

Sem tipo registrado (ou com anotação que não se resolve, como import só sob
`TYPE_CHECKING`), vale o nome: `user`, `current_user`, `actor`,
`requester` ou `principal` (`USER_PARAM_NAMES`). `user_param="..."` nomeia
o parâmetro de vez.

!!! tip "Num projeto Django"
    Registre o model de usuário uma vez, no `ready()` de um `AppConfig`:
    `register_user_type(get_user_model())`. Os guards levantam
    `make_error(ForbiddenError, ...)`, e um middleware seu traduz
    `TempestError` para a resposta com `error.status_code`.

!!! info "O que o `tempest-fastapi-sdk` registra"
    O SDK registra o `BaseModel` do SQLAlchemy como tipo de usuário e o
    `AppException` como tipo de recusa (`register_denial_type`), porque o
    `AppException` base não é um `TempestError` (as categorias dele são).
    Os dois registros são do processo.

## Recapitulando

- `PermissionRegistry`/`has_perm`: regra por objeto, superusuário e
  conjunto estático.
- `@requires(guard, ...)`: guards antes do corpo, em qualquer camada.
- `register_user_type` diz quem é usuário; `register_denial_type`, quais
  exceções são recusa.
- A recusa sai de `make_error(ForbiddenError, ...)`: a camada web troca a
  classe sem você mudar nada.
