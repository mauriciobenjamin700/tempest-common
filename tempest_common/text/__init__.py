"""Text matching without a model: normalization, edit distance, fuzzy lookup.

For "what did the user mean?" over a known list of names — cities, products,
categories — lexical matching answers faster and more predictably than an
embedding model: no weights, no GPU, a typo costs one edit. Semantic search
over free-form passages lives in ``tempest_fastapi_sdk.genai`` and ``tempest-agents``
(``Embedder``, ``Retriever``, ``HybridRetriever``).

* :func:`normalize_text` / :func:`strip_accents` / :func:`tokenize` — one
  canonical form (no accents, case folded, punctuation as spaces), tokens
  with their offsets in the original string.
* :func:`normalize_unicode` — ``unicodedata.normalize`` in linear time, for text
  a stranger wrote.
* :func:`levenshtein` / :func:`similarity` / :func:`trigrams` — edit
  distance with adjacent swaps, the ``0..1`` ratio, the trigram set.
* :class:`FuzzyIndex` — names to values, exact and typo-tolerant search
  through a trigram index.
* :func:`to_snake_case` — a class name as a stable identifier.

No dependency beyond the standard library.
"""

from tempest_common.text.fuzzy import FuzzyIndex as FuzzyIndex
from tempest_common.text.fuzzy import FuzzyMatch as FuzzyMatch
from tempest_common.text.fuzzy import max_edits as max_edits
from tempest_common.text.naming import to_snake_case as to_snake_case
from tempest_common.text.normalize import MAX_COMBINING_RUN as MAX_COMBINING_RUN
from tempest_common.text.normalize import Token as Token
from tempest_common.text.normalize import normalize_text as normalize_text
from tempest_common.text.normalize import normalize_unicode as normalize_unicode
from tempest_common.text.normalize import strip_accents as strip_accents
from tempest_common.text.normalize import tokenize as tokenize
from tempest_common.text.similarity import levenshtein as levenshtein
from tempest_common.text.similarity import similarity as similarity
from tempest_common.text.similarity import trigrams as trigrams

__all__: list[str] = [
    "MAX_COMBINING_RUN",
    "FuzzyIndex",
    "FuzzyMatch",
    "Token",
    "levenshtein",
    "max_edits",
    "normalize_text",
    "normalize_unicode",
    "similarity",
    "strip_accents",
    "to_snake_case",
    "tokenize",
    "trigrams",
]
