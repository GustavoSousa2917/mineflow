# Filtros

O motor recebe os registros normalizados de qualquer coletor. `CollectionRequest(resource, fields=None, filters=None)` aceita uma expressão declarativa ou uma função Python. A seleção de campos acontece depois do filtro, de modo que o filtro pode consultar campos ausentes da projeção final. Sem filtro, todos os registros examinados são aceitos.

## Expressões declarativas

```text
expressão = {"op": operador, "field": campo, "value": escalar}
          | {"op": "and" | "or", "args": [expressão, ...]}
          | {"op": "not", "args": [expressão]}
escalar   = string | booleano | inteiro | float finito | None
```

Uma condição possui as chaves `op`, `field` e `value`. O campo identifica uma chave de primeiro nível. Uma expressão lógica possui `op` e `args`, uma lista ou tupla de expressões. Use `and` e `or` com pelo menos um operando e `not` com exatamente um. A avaliação lógica usa curto-circuito. A validação percorre todos os operandos antes de qualquer acesso à fonte, inclusive quando a solicitação é produzida durante a preparação de um lote.

```python
from mineflow import CollectionRequest

request = CollectionRequest(
    "commits",
    fields=["sha", "subject"],
    filters={"op": "startswith", "field": "subject", "value": "refactor:"},
)
```

Esse filtro identifica candidatos a refatoração pelo assunto registrado. A confirmação de um padrão de projeto exige evidências na aplicação consumidora.

| Operadores | Semântica |
| --- | --- |
| `eq`, `ne` | Comparam strings, booleanos, números finitos e `None`. Inteiros e floats são comparáveis entre si. Booleanos são uma categoria à parte e `True` difere de `1`. Escalares de categorias diferentes são desiguais. |
| `lt`, `lte`, `gt`, `gte` | Ordem numérica entre números finitos ou ordem lexicográfica entre strings. Comparações entre categorias diferentes não correspondem. |
| `startswith`, `endswith`, `contains` | Operações sobre strings sensíveis a maiúsculas, minúsculas e acentos. `contains` testa substring. A gramática aceita apenas operandos escalares e não oferece pertencimento a coleções. |
| `before`, `after` | Comparação estrita de instantes em UTC. Aceitam strings `YYYY-MM-DDTHH:MM:SS[.fração](Z ou ±HH:MM)` com um a seis dígitos na fração, quando presente. Os dois limites são exclusivos. Instantes equivalentes com fusos diferentes ficam fora de ambos. Datas inválidas, sem fuso ou fora do intervalo representável em UTC são rejeitadas como operandos e não correspondem em registros. A versão atual oferece somente limites temporais exclusivos. `lte` e `gte` sobre strings continuam lexicográficos. |

Uma condição sobre um campo ausente, um registro com tipo incompatível com o operador ou um instante inválido é falsa. `None` em um campo presente pode ser comparado com `eq` ou `ne`. A negação inverte o resultado da expressão inteira. Por exemplo, `not(eq(campo, None))` corresponde quando o campo está ausente e é falso quando o campo está presente com `None`. Expressões regulares ficam fora da API desta etapa.

Cada solicitação aceita até oito níveis, contando a raiz como um, e até 64 nós. Ciclos são rejeitados. Expressões e operandos validados são copiados em um formato imutável no manifesto. Os operandos declarativos ficam visíveis no manifesto. O validador rejeita credenciais explícitas em autoridades de URLs reconhecíveis, inclusive dentro de outra URL, e identificadores de URL com query ou fragmento. Use apenas campos e valores públicos. Segredos opacos ou em segmentos de caminho podem passar por essa validação.

## Filtros personalizados

Passe uma função que recebe um `Mapping[str, object]` e devolve um `bool` genuíno. O mapeamento recebido é de somente leitura no primeiro nível. Os valores internos são compartilhados com o coletor e possivelmente com outros resultados. Um predicado que altera uma lista ou um dicionário interno pode alterar esses registros. Use predicados confiáveis e sem mutações. A validação prévia reconhece o objeto chamável. Um objeto que também é um mapeamento segue a gramática declarativa. A execução e o retorno são verificados ao avaliar o registro. Exceções da função propagam para o consumidor.

O manifesto registra a limitação `custom_filter` e exclui a função. Para reproduzir a coleta, preserve externamente o código, a versão e os parâmetros do predicado, além das dependências e de qualquer estado externo que influencie sua decisão. Prefira funções determinísticas e expressões declarativas quando bastarem.

## Contagem e falhas

- `examined_count` informa quantos registros tiveram seu destino definido pela solicitação, seja como aceitos ou descartados. Um registro cuja leitura operacional foi interrompida antes dessa decisão fica fora das contagens.
- `accepted_count` coincide com `record_count` e com a quantidade de registros retornados.
- `discarded_count` informa quantos registros foram rejeitados pelo filtro.

Uma coleta concluída com todos os registros descartados devolve `EMPTY`. Se o coletor sinalizar falha operacional depois de alguns registros, o estado será `PARTIAL` quando houver algum registro aceito e `FAILED` quando todos tiverem sido descartados. A falha continua registrada no manifesto em ambos os casos. Erros inesperados do coletor e exceções de filtros personalizados propagam.

## Intervalos temporais

`at_or_before` e `at_or_after` incluem o instante de referência. A função `time_window` combina dois limites e por padrão constrói um intervalo que inclui o início e exclui o fim. As comparações exigem fuso explícito e são feitas por instante. Consulte o [guia de relações e intervalos](relationships.md).
