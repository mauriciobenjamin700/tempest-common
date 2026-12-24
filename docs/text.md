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
| `tokenize` | palavras normalizadas com a posição no texto original |
| `levenshtein` | número de edições (inserir, apagar, trocar, inverter vizinhas) |
| `similarity` | `1 - edições / tamanho do maior`, de `0.0` a `1.0` |
| `FuzzyIndex` | nomes para valores, busca exata e com erro |
| `to_snake_case` | nome de classe para identificador: `OrderItem` vira `order_item`; cada maiúscula abre uma palavra, então `HTTPLog` vira `h_t_t_p_log` |

`FuzzyIndex.search` usa um índice de trigramas para não comparar a consulta
com todo nome, e o filtro não perde nenhum nome que a distância de edição
aceitaria no `cutoff` pedido.

## Recapitulando

- `FuzzyIndex` para buscar numa lista fixa de nomes.
- Só biblioteca padrão, nenhuma dependência.
