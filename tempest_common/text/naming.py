"""Name conversions shared by an ORM layer and its migration tooling."""

import re

_CAMEL_TO_SNAKE_RE = re.compile(r"(?<!^)(?=[A-Z])")


def to_snake_case(name: str) -> str:
    """Convert ``CamelCase`` to ``snake_case``.

    Used wherever a Python class name has to become a stable database
    identifier — a table name, a PostgreSQL ``ENUM`` type name — so the
    same class always yields the same identifier across machines and
    across a model/migration pair that never see each other.

    Every capital after the first letter starts a word, acronyms included.
    That is part of the contract: a table already named ``h_t_t_p_log`` must
    keep its name.

    Args:
        name (str): The class name to convert.

    Returns:
        str: The snake_case version.

    Examples:
        >>> to_snake_case("OrderItem")
        'order_item'
        >>> to_snake_case("HTTPLog")
        'h_t_t_p_log'
    """
    return _CAMEL_TO_SNAKE_RE.sub("_", name).lower()


__all__: list[str] = ["to_snake_case"]
