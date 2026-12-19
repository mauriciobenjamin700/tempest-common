---
description: "Framework-free authorization: object-level rules with PermissionRegistry and has_perm, and the @requires decorator with guards at any layer."
---

# Authorization

Two questions a permission system answers, neither of which needs a web
framework:

- **"May this user do this to this object?"** Delete *this* order, edit
  *this* invoice. The answer depends on the row (owner, tenant, state), not
  just the role. That is `PermissionRegistry`.
- **"Does this function only run for whoever passes these guards?"** A guard
  is a function that receives the user and returns it or refuses. That is
  `@requires`, which works the same on a view, a controller, a service or a
  task.

Both raise their denial through `make_error(ForbiddenError, ...)`
([Errors](errors.md)): with nothing registered you get this package's
`ForbiddenError`; with `tempest-fastapi-sdk`, its `ForbiddenException`,
with the same `FORBIDDEN` code.

## Complete example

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

## Object-level rules

`registry.rule("order.delete")` (or `permission("order.delete")` on the
process-wide `default_registry`) registers a `(user, obj) -> bool`
predicate, sync or `async`. The order of `has_perm(user, perm, obj)`:

1. `user` is `None` → `False`.
2. Superuser (by default, a truthy `user.is_admin`) → `True`.
3. A rule exists for `perm`: with `obj`, granted when **any** rule
   approves; without `obj`, granted when a rule approves **or** the static
   set holds `perm`.
4. No rule: the static set (by default, `user.permissions`) decides, and
   applies to every object.

The key accepts a trailing wildcard: `"order.*"` covers `"order.delete"`,
and `"*"` covers everything. `check_permission` does the same and raises
instead of returning `False`.

!!! info "Process state"
    There is one `default_registry` per process. `tempest-fastapi-sdk`
    re-exports this same object, so a rule registered on one side holds on
    the other. In tests, call `default_registry.clear()` on teardown.

## `@requires` and guards

A guard receives the user and:

- **refuses by raising** a `TempestError` (preferably through
  `make_error`);
- **returns the user**, which becomes what the next guard and the function
  see (that is how `User | None` becomes `User`), or `None` to leave it;
- may declare a second parameter `meta: dict[str, Any]`, which receives the
  decorator's `meta=` and, with `include_args=True`, the call's arguments.

Misuse (a guard that is not callable, the wrong arity, an `async` guard on
a sync function, a user parameter that cannot be found) raises
`TempestPermissionError` **at decoration**, that is, at import. A guard
that refuses with an exception outside the denial types, or returns
`False` instead of raising, warns with `GuardContractWarning` at call
time.

## Which parameter is the user

`register_user_type(User)` tells `@requires` that subclasses of `User` are
users. It then finds the parameter by annotation, under any name, and warns
when a guard returns something that is not a user.

With no registered type (or an annotation that does not resolve, such as an
import under `TYPE_CHECKING` only), the name decides: `user`,
`current_user`, `actor`, `requester` or `principal`
(`USER_PARAM_NAMES`). `user_param="..."` names the parameter outright.

!!! tip "In a Django project"
    Register the user model once, in an `AppConfig.ready()`:
    `register_user_type(get_user_model())`. Guards raise
    `make_error(ForbiddenError, ...)`, and a middleware of yours translates
    `TempestError` into the response with `error.status_code`.

!!! info "What `tempest-fastapi-sdk` registers"
    The SDK registers its SQLAlchemy `BaseModel` as the user type and
    `AppException` as a denial type (`register_denial_type`), because the
    base `AppException` is not a `TempestError` (its categories are). Both
    registrations are process-wide.

## Recap

- `PermissionRegistry`/`has_perm`: object-level rules, superuser and the
  static set.
- `@requires(guard, ...)`: guards before the body, at any layer.
- `register_user_type` says who is a user; `register_denial_type`, which
  exceptions are denials.
- The denial comes from `make_error(ForbiddenError, ...)`: the web layer
  swaps the class without you changing anything.
