---
description: "Paginação por página, cursor e delta-sync, e busca textual: schemas de requisição e envelopes, com order_by e colunas de busca recusados sem framework."
---

# Paginação e busca

Toda listagem recebe as mesmas perguntas na query string: qual página, quantos
itens, ordenado por qual coluna. Os schemas de `tempest_common.schemas`
respondem isso com validação Pydantic e sem framework nenhum — o mesmo
`ProductFilterSchema` serve a uma view Django e a uma rota FastAPI.

Os nomes dos campos são os argumentos do `BaseRepository.paginate` do
`tempest-fastapi-sdk` (`page`, `page_size`, `order_by`, `ascending`), então
quem usa o SDK repassa o schema sem renomear nada. Quem não usa recebe os
mesmos valores já validados e fatia o próprio queryset.

## Paginação por página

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

O que aconteceu:

1. `"2"` e `"10"` viraram `int`: a query string chega como texto e o Pydantic
   converte.
2. `get_conditions()` devolve só os filtros de domínio (`category`), e
   `get_pagination_conditions()` só as chaves de paginação. `is_active`, que
   ninguém mandou, fica de fora dos dois.
3. `orderable_columns` recusa qualquer coluna fora do conjunto com
   `OrderByNotAllowedError` (`422`, `code="ORDER_BY_NOT_ALLOWED"`), e
   `details["allowed"]` lista **só** o conjunto declarado.
4. `max_page_size = 50` reescreve o `le=` do campo `page_size`: a recusa é o
   `less_than_equal` do próprio Pydantic e o JSON schema publica o `maximum`.

!!! warning "Ordenar é um oráculo"
    Quem controla uma linha descobre o valor de outra por busca binária, só
    olhando onde a própria linha cai na ordenação. Sem `orderable_columns`,
    `order_by=hashed_password` ordena por hash. Declare o conjunto em toda
    listagem pública.

O teto padrão de `page_size` é `DEFAULT_MAX_PAGE_SIZE` (`100`);
`max_page_size = None` tira o teto. O exemplo que passa do teto sai do JSON Schema.

## Cursor, `size` e busca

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

- `CompactPaginationFilterSchema` lê o tamanho da página de `?size=` e
  `CompactPaginationSchema` o publica como `size`, para serviço que já
  publicou esse nome. Em Python o campo continua `page_size`.
- `CursorPaginationFilterSchema` e `CursorPaginationSchema` são a paginação
  por cursor: sem `COUNT(*)` e estável sob inserção concorrente.
  `encode_cursor` e `decode_cursor` serializam o estado num texto base64
  seguro para URL; `decode_cursor` levanta `ValueError` em cursor inválido.
  O teto de `limit` é `DEFAULT_MAX_CURSOR_LIMIT` (`500`), trocado por
  `max_limit`.
- `SyncFilterSchema` e `SyncPaginationSchema` são o pull de delta-sync de um
  cliente offline: o cliente guarda o `server_time` da resposta e o devolve
  como `since` no próximo pull.
- `BaseSearchSchema` traz `q` (1 a `DEFAULT_MAX_SEARCH_TERM` = `256`
  caracteres) e `fields`. Com `searchable_columns` declarado, coluna fora do
  conjunto é recusada com `InvalidInputError` (`code="VALIDATION_ERROR"`,
  `details={"field": ..., "allowed": [...]}`) e o conjunto aparece como
  `enum` no JSON schema.

## A camada web troca a exceção

Os schemas não fazem `raise OrderByNotAllowedError(...)`: constroem o erro com
[`make_error`](errors.md). Uma camada web registra uma subclasse uma vez por
processo e passa a receber a dela, com `code` e `details` intactos:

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

É assim que o `tempest-fastapi-sdk` vai devolver o `OrderByNotAllowedException`
e o `ValidationException` de sempre para quem usa FastAPI, enquanto um projeto
Django captura `OrderByNotAllowedError` e `InvalidInputError`.

## Recapitulando

- `BasePaginationFilterSchema` + `BasePaginationSchema[T]` para página;
  `Cursor*` para cursor; `Sync*` para delta-sync; `Compact*` para `?size=`.
- Declare `orderable_columns` (e `searchable_columns` na busca) em toda
  listagem pública.
- A recusa sai de `make_error`: `OrderByNotAllowedError` ou
  `InvalidInputError` sem registro, a classe da camada web com registro.
