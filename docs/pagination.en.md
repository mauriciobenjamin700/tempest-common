---
description: "Page, cursor and delta-sync pagination plus text search: request schemas and envelopes, with order_by and search columns refused without a framework."
---

# Pagination and search

Every listing gets the same questions in its query string: which page, how
many items, sorted by which column. The schemas in `tempest_common.schemas`
answer them with Pydantic validation and no framework at all — the same
`ProductFilterSchema` serves a Django view and a FastAPI route.

The field names are the arguments of `tempest-fastapi-sdk`'s
`BaseRepository.paginate` (`page`, `page_size`, `order_by`, `ascending`), so
an SDK user passes the schema through without renaming anything. Everyone
else gets the same values, already validated, and slices their own queryset.

## Page pagination

```python
from tempest_common.errors import InvalidInputError
from tempest_common.schemas import (
    BasePaginationFilterSchema,
    BasePaginationSchema,
    BaseSchema,
    OrderByNotAllowedError,
)


class ProductFilterSchema(BasePaginationFilterSchema):
    orderable_columns = frozenset({"created_at", "name"})
    max_page_size = 50
    category: str | None = None


class ProductSchema(BaseSchema):
    name: str


filters: ProductFilterSchema = ProductFilterSchema.model_validate(
    {"page": "2", "page_size": "10", "order_by": "name", "category": "café"}
)
print(filters.get_conditions())  # {'category': 'café'}
print(filters.get_pagination_conditions())  # {'page': 2, 'page_size': 10, 'order_by': 'name', 'ascending': True}

try:
    ProductFilterSchema(order_by="hashed_password")
except OrderByNotAllowedError as exc:
    print(exc.code, exc.details)  # ORDER_BY_NOT_ALLOWED {'order_by': 'hashed_password', 'allowed': ['created_at', 'name']}
    print(isinstance(exc, InvalidInputError), exc.status_code)  # True 422

print(ProductFilterSchema.model_json_schema()["properties"]["page_size"]["maximum"])  # 50

names: list[str] = ["Café", "Chá", "Mate"]
page: BasePaginationSchema[ProductSchema] = BasePaginationSchema[ProductSchema](
    items=[ProductSchema(name=n) for n in names[:2]],
    total=len(names),
    page=1,
    page_size=2,
    pages=2,
)
print(page.to_json())  # {"items":[{"name":"Café"},{"name":"Chá"}],"total":3,"page":1,"page_size":2,"pages":2}
```

What happened:

1. `"2"` and `"10"` became `int`: the query string arrives as text and
   Pydantic converts it.
2. `get_conditions()` returns only the domain filters (`category`), and
   `get_pagination_conditions()` only the pagination keys. `is_active`,
   which nobody sent, is left out of both.
3. `orderable_columns` refuses every column outside the set with
   `OrderByNotAllowedError` (`422`, `code="ORDER_BY_NOT_ALLOWED"`), and
   `details["allowed"]` lists **only** the declared set.
4. `max_page_size = 50` rewrites the `le=` bound of `page_size`: the refusal
   is Pydantic's own `less_than_equal` and the JSON schema publishes the
   `maximum`.

!!! warning "Sorting is an oracle"
    A caller who controls one row learns another row's value by binary
    search, just by watching where their own row lands. Without
    `orderable_columns`, `order_by=hashed_password` sorts by hash. Declare
    the set on every public listing.

The default `page_size` ceiling is `DEFAULT_MAX_PAGE_SIZE` (`100`);
`max_page_size = None` removes it. An example above the ceiling leaves the JSON schema.

## Cursor, `size` and search

```python
from tempest_common.errors import InvalidInputError
from tempest_common.schemas import (
    BaseSchema,
    BaseSearchSchema,
    CompactPaginationFilterSchema,
    CursorPaginationFilterSchema,
    CursorPaginationSchema,
    decode_cursor,
    encode_cursor,
)


class ProductSearchSchema(BaseSearchSchema):
    searchable_columns = frozenset({"name", "sku"})


body: ProductSearchSchema = ProductSearchSchema(q="café", fields=["name"])
print(body.q, body.fields)  # café ['name']
print(ProductSearchSchema.model_json_schema()["properties"]["fields"]["items"])  # {'enum': ['name', 'sku'], 'type': 'string'}

try:
    ProductSearchSchema(q="café", fields=["hashed_password"])
except InvalidInputError as exc:
    print(exc.code, exc.details["allowed"])  # VALIDATION_ERROR ['name', 'sku']

compact: CompactPaginationFilterSchema = CompactPaginationFilterSchema.model_validate(
    {"size": 50}
)
print(compact.page_size)  # 50

cursor: str = encode_cursor({"id": 41, "value": "2026-01-01T00:00:00Z"})
print(decode_cursor(cursor))  # {'id': 41, 'value': '2026-01-01T00:00:00Z'}

filters: CursorPaginationFilterSchema = CursorPaginationFilterSchema(
    cursor=cursor, limit=2
)
print(filters.get_pagination_conditions()["limit"])  # 2

class NoteSchema(BaseSchema):
    id: int


envelope: CursorPaginationSchema[NoteSchema] = CursorPaginationSchema[NoteSchema](
    items=[NoteSchema(id=40), NoteSchema(id=39)],
    next_cursor=encode_cursor({"id": 39}),
    has_more=True,
    limit=2,
)
print(envelope.has_more, decode_cursor(envelope.next_cursor or ""))  # True {'id': 39}
```

- `CompactPaginationFilterSchema` reads the page size from `?size=` and
  `CompactPaginationSchema` publishes it as `size`, for a service that
  already published that name. In Python the field stays `page_size`.
- `CursorPaginationFilterSchema` and `CursorPaginationSchema` are cursor
  pagination: no `COUNT(*)`, stable under concurrent inserts.
  `encode_cursor` and `decode_cursor` serialize the state into URL-safe
  base64 text; `decode_cursor` raises `ValueError` on an invalid cursor. The
  `limit` ceiling is `DEFAULT_MAX_CURSOR_LIMIT` (`500`), changed with
  `max_limit`.
- `SyncFilterSchema` and `SyncPaginationSchema` are an offline client's
  delta-sync pull: the client keeps the response's `server_time` and sends
  it back as `since` on the next pull.
- `BaseSearchSchema` carries `q` (1 to `DEFAULT_MAX_SEARCH_TERM` = `256`
  characters) and `fields`. With `searchable_columns` declared, a column
  outside the set is refused with `InvalidInputError`
  (`code="VALIDATION_ERROR"`, `details={"field": ..., "allowed": [...]}`)
  and the set shows as an `enum` in the JSON schema.

## The web layer swaps the exception

The schemas do not `raise OrderByNotAllowedError(...)`: they build the error
with [`make_error`](errors.md). A web layer registers a subclass once per
process and gets its own back, `code` and `details` intact:

```python
from tempest_common.errors import register_error_class
from tempest_common.schemas import BasePaginationFilterSchema, OrderByNotAllowedError


class ListingFilterSchema(BasePaginationFilterSchema):
    orderable_columns = frozenset({"name"})


class HttpOrderByError(OrderByNotAllowedError):
    status_code: int = 400


register_error_class(OrderByNotAllowedError, HttpOrderByError)
try:
    ListingFilterSchema(order_by="wallet")
except OrderByNotAllowedError as exc:
    print(type(exc).__name__, exc.status_code, exc.code)  # HttpOrderByError 400 ORDER_BY_NOT_ALLOWED
register_error_class(OrderByNotAllowedError, None)
```

That is how `tempest-fastapi-sdk` will hand FastAPI users the usual
`OrderByNotAllowedException` and `ValidationException`, while a Django
project catches `OrderByNotAllowedError` and `InvalidInputError`.

## Recap

- `BasePaginationFilterSchema` + `BasePaginationSchema[T]` for pages;
  `Cursor*` for cursors; `Sync*` for delta-sync; `Compact*` for `?size=`.
- Declare `orderable_columns` (and `searchable_columns` for search) on every
  public listing.
- The refusal comes from `make_error`: `OrderByNotAllowedError` or
  `InvalidInputError` with nothing registered, the web layer's class with a
  registration.
