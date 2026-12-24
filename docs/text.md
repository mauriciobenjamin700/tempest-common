---
description: "Casamento de texto sem modelo: normalização, distância de edição, similaridade e FuzzyIndex tolerante a erro de digitação."
---

# Texto

Para "o que o usuário quis dizer?" sobre uma lista conhecida de nomes —
cidades, produtos, categorias — casamento léxico responde mais rápido e de
forma mais previsível que um modelo de embedding: sem pesos, sem GPU, e um
erro de digitação custa uma edição.

## Exemplo completo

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

## As peças

| Função | O que faz |
| --- | --- |
| `normalize_text` | tira acento, baixa a caixa, pontuação vira espaço |
| `normalize_unicode` | `unicodedata.normalize` em tempo linear, para texto que veio de fora |
| `tokenize` | palavras normalizadas com a posição no texto original |
| `levenshtein` | número de edições (inserir, apagar, trocar, inverter vizinhas) |
| `similarity` | `1 - edições / tamanho do maior`, de `0.0` a `1.0` |
| `FuzzyIndex` | nomes para valores, busca exata e com erro |
| `to_snake_case` | nome de classe para identificador: `OrderItem` vira `order_item`; cada maiúscula abre uma palavra, então `HTTPLog` vira `h_t_t_p_log` |

`FuzzyIndex.search` usa um índice de trigramas para não comparar a consulta
com todo nome, e o filtro não perde nenhum nome que a distância de edição
aceitaria no `cutoff` pedido.

## Normalizar o que um estranho digitou

No Python 3.12 e no 3.13, `unicodedata.normalize` leva tempo quadrático quando
uma letra vem seguida de muitos acentos avulsos. Um nome de 64 KB trava o
processo por cerca de um segundo, e num servidor assíncrono todo mundo espera.
`normalize_unicode` corta a sequência em 30 acentos antes, o limite do Unicode
para texto de streaming (UAX #15), e devolve o mesmo resultado para qualquer
texto de verdade:

```python
from tempest_common.text import normalize_unicode

print(normalize_unicode("Joa\u0303o"))  # João
print(normalize_unicode("ｃｕｐｏｍ", "NFKC"))  # cupom
print(len(normalize_unicode("a" + "\u0301" * 50_000)))  # 30
```

`strip_accents`, `normalize_text`, `mask_person_name`, a busca de cidade e o nome
do arquivo no upload TUS já passam por ela.

## Recapitulando

- `FuzzyIndex` para buscar numa lista fixa de nomes.
- Só biblioteca padrão, nenhuma dependência.
