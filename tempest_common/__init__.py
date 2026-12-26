"""Framework-free building blocks shared by the Tempest packages.

``tempest-common`` holds what ``tempest-fastapi-sdk`` and ``tempest-agents``
both need and that does not depend on a web framework or an ORM: the base
Pydantic schema, the enum bases, the request-id context variable, the async
HTTP client with its retry policy and SSRF guard, the model lifecycle, text
matching, and small helpers.

Every public name lives in its subpackage (``tempest_common.schemas``,
``tempest_common.http``...); the package root only carries ``__version__``.
"""

__version__: str = "0.11.0"

__all__: list[str] = ["__version__"]
