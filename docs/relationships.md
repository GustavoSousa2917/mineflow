# Composição, relacionamentos e intervalos

`join_results(left, right, left_key="id", right_key="number")` associa campos de primeiro nível. Preserva a ordem do resultado esquerdo e a ordem das correspondências no resultado direito. Duplicatas geram um par por ocorrência, permitindo relações de um-para-muitos e de muitos-para-muitos. Strings, inteiros e booleanos são chaves exatas, distinguindo `True` de `1`. Chave inválida, ausente ou nula gera `unknown`; sem par numa entrada direita completa o estado é `unmatched_in_input`. Essa ausência vale apenas para os registros fornecidos, considerando sua projeção e filtros. Uma entrada direita parcial ou com falha gera `unknown` quando não há par.

Para combinar Git local e GitHub, defina `repository="owner/repo"` em `Miner.from_git`, valide externamente a identidade do repositório local e informe `repository_identity="owner/repo"` em `join_results` com `left_key="sha"`. A associação exige SHAs completos iguais. O manifesto registra que a identidade foi declarada pelo consumidor.

`compose_results(*results)` reúne coletas sem inferir relações. Cada linha carrega `source_index`, que aponta para o manifesto em `source_metadata.inputs`. Ambos os mecanismos materializam os resultados e aceitam `max_rows` (padrão 10.000). Uma interrupção devido ao limite ou uma entrada incompleta mantém os dados conhecidos e sinaliza `PARTIAL` ou `FAILED`. Os manifestos de origem preservam revisões, recursos, parâmetros, limitações e falhas. JSON inclui a composição e sua proveniência. CSV codifica os registros aninhados conforme o [guia de exportação](exporting.md).

## Evidências GitHub

| Recurso ou função | Entrada | Evidência |
| --- | --- | --- |
| `commit_pull_requests` | `parameters={"sha": sha_completo}` | PRs associados ao SHA conforme a API. A cobertura depende do GitHub e da branch padrão. [Endpoint oficial](https://docs.github.com/en/rest/commits/commits?apiVersion=2026-03-10#list-pull-requests-associated-with-a-commit) |
| `pull_request_commits` | `parameters={"number": numero}` | Commits do PR conforme a API. A resposta que chega ao teto de 250 é marcada como incompleta porque pode haver outros commits. [Endpoint oficial](https://docs.github.com/en/rest/pulls/pulls?apiVersion=2026-03-10#list-commits-on-a-pull-request) |
| `pull_request_comments` | `parameters={"number": numero}` | Discussão geral do PR. |
| `pull_request_review_comments` | `parameters={"number": numero}` | Comentários de revisão de código. |
| `textual_references(result, field=...)` | `message` de commits ou `body` de PRs, issues e comentários | Reconhece `#17`, `owner/repo#17` e URLs de issues e PRs no domínio github.com. Preserva trecho, posição em caracteres Unicode, identidade fornecida e alvo. A forma curta deixa o tipo do alvo indefinido. Texto ausente sinaliza incompletude. |
| `temporal_evidence(result, field=..., start=..., end=...)` | Campo temporal e intervalo | Registros no intervalo. Datas ausentes ou inválidas são contabilizadas e sinalizam incompletude. |

Referências textuais são evidências da menção. Podem estar em citações ou exemplos e exigem verificação do alvo. A MineFlow não infere motivação, causalidade nem relações adicionais. Respostas remotas paginadas podem mudar durante a execução. Os endpoints de relacionamento preservam o SHA ou número de entrada como evidência, sem inventar uma revisão para o conjunto.

## Intervalos

```python
from mineflow import Miner, time_window

miner = Miner.from_github("octocat/Hello-World")
issues = miner.collect(
    "issues",
    filters=time_window("created_at", "2025-01-01T00:00:00Z", "2025-03-01T00:00:00Z"),
)
```

Os limites são comparados por instante e precisam conter fuso explícito. O padrão inclui o início e exclui o fim. `include_start` e `include_end` permitem alterar essa política. O filtro local descarta datas ausentes ou inválidas. Para contabilizá-las como evidência indisponível, use `temporal_evidence` sobre uma coleta mais ampla. Igualdade dos limites é válida e só inclui aquele instante se ambos forem inclusivos.

Para data de abertura use `created_at` em issues e PRs. Outros campos incluem `updated_at`, `closed_at`, `merged_at` em PRs, `published_at` em releases e `authored_at` ou `committed_at` em commits, conforme o recurso. O parâmetro remoto `since` em issues atua sobre atualizações e não substitui o filtro de abertura. O manifesto mantém os parâmetros remotos separados dos filtros locais. [Parâmetros do endpoint de issues](https://docs.github.com/en/rest/issues/issues?apiVersion=latest)

O consumidor calcula as datas. Subtrair dois meses de calendário depende dos dias do mês e da regra aplicada a datas como 31 de março. Subtrair 60 dias representa uma duração fixa.
