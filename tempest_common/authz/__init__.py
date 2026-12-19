"""Authorization without a framework: object-level rules and ``@requires``.

* :class:`PermissionRegistry`, :func:`permission`, :func:`has_perm` and
  :func:`check_permission` answer "may this user do this to this object?"
  through registered predicates, with a superuser bypass and a static
  permission fallback.
* :func:`requires` runs guard functions on the user before a function's
  body, at any layer; :func:`register_user_type` tells it which classes are
  users and :func:`register_denial_type` which exceptions are denials.

The framework-free half of ``tempest_fastapi_sdk.authz``; its FastAPI
dependency (``make_permission_checker``) stays in the SDK.
"""

from tempest_common.authz.permissions import PermissionCheck as PermissionCheck
from tempest_common.authz.permissions import PermissionMixin as PermissionMixin
from tempest_common.authz.permissions import (
    PermissionRegistry as PermissionRegistry,
)
from tempest_common.authz.permissions import (
    PermissionResolver as PermissionResolver,
)
from tempest_common.authz.permissions import (
    SuperuserPredicate as SuperuserPredicate,
)
from tempest_common.authz.permissions import check_permission as check_permission
from tempest_common.authz.permissions import default_registry as default_registry
from tempest_common.authz.permissions import has_perm as has_perm
from tempest_common.authz.permissions import permission as permission
from tempest_common.authz.requires import USER_PARAM_NAMES as USER_PARAM_NAMES
from tempest_common.authz.requires import Guard as Guard
from tempest_common.authz.requires import (
    GuardContractWarning as GuardContractWarning,
)
from tempest_common.authz.requires import (
    TempestPermissionError as TempestPermissionError,
)
from tempest_common.authz.requires import declared_guards as declared_guards
from tempest_common.authz.requires import guard_metadata as guard_metadata
from tempest_common.authz.requires import guarded_user_param as guarded_user_param
from tempest_common.authz.requires import (
    register_denial_type as register_denial_type,
)
from tempest_common.authz.requires import register_user_type as register_user_type
from tempest_common.authz.requires import requires as requires

__all__: list[str] = [
    "USER_PARAM_NAMES",
    "Guard",
    "GuardContractWarning",
    "PermissionCheck",
    "PermissionMixin",
    "PermissionRegistry",
    "PermissionResolver",
    "SuperuserPredicate",
    "TempestPermissionError",
    "check_permission",
    "declared_guards",
    "default_registry",
    "guard_metadata",
    "guarded_user_param",
    "has_perm",
    "permission",
    "register_denial_type",
    "register_user_type",
    "requires",
]
