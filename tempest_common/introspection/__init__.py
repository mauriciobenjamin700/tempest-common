"""Signature introspection: :func:`accepts_keyword`.

For a library that calls a method its consumer may override: passing a new
keyword to an old override is a runtime ``TypeError`` that no type checker
sees, because the override lives in the consumer's code. Read the signature
once and forward the keyword only when it is accepted.
"""

from tempest_common.introspection.signature import (
    accepts_keyword as accepts_keyword,
)

__all__: list[str] = ["accepts_keyword"]
