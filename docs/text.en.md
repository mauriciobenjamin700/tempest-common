---
description: "Text matching without a model: normalization, edit distance, similarity and a typo-tolerant FuzzyIndex."
---

# Text

For "what did the user mean?" over a known list of names — cities,
products, categories — lexical matching answers faster and more predictably
than an embedding model: no weights, no GPU, and a typo costs one edit.

## Complete example

```python
from tempest_common.text import FuzzyIndex, levenshtein, normalize_text, similarity, tokenize

print(normalize_text("  São-Paulo,  SP "))  # sao paulo sp
print(levenshtein("paulo", "paolo"))  # 1
print(round(similarity("salvador", "salvadro"), 3))  # 0.875
print([token.text for token in tokenize("Rio de Janeiro!")])  # ['rio', 'de', 'janeiro']

cities: FuzzyIndex[int] = FuzzyIndex([("São Paulo", 3550308), ("Santos", 3548500)])
print(cities.exact("SAO PAULO"))  # [3550308]
best = cities.search("sao paolo")[0]
print(best.key, best.value, round(best.score, 3))  # sao paulo 3550308 0.889
```

## The pieces

| Function | What it does |
| --- | --- |
| `normalize_text` | strips accents, folds case, punctuation becomes space |
| `tokenize` | normalized words with their position in the original text |
| `levenshtein` | number of edits (insert, delete, substitute, swap neighbours) |
| `similarity` | `1 - edits / longer length`, from `0.0` to `1.0` |
| `FuzzyIndex` | names to values, exact and typo-tolerant search |
| `to_snake_case` | class name to identifier: `OrderItem` becomes `order_item`; every capital starts a word, so `HTTPLog` becomes `h_t_t_p_log` |

`FuzzyIndex.search` uses a trigram index so it does not compare the query
with every name, and the filter loses no name the edit distance would accept
at the requested `cutoff`.

## Recap

- `FuzzyIndex` to search a fixed list of names.
- Standard library only, no dependency.
