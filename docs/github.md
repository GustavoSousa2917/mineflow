# Integração GitHub REST

A MineFlow usa `GET` e fixa `X-GitHub-Api-Version: 2026-03-10`, com `Accept: application/vnd.github+json`. Para usar sem rede nos exemplos, acrescente `--offline-demo`. A suíte usa transportes injetados e dados sintéticos. [Versões da API REST](https://docs.github.com/en/rest/about-the-rest-api/api-versions)

## Uso e autenticação

```python
from mineflow import CollectionRequest, Miner
from mineflow.collectors import github_collectors
from mineflow.enrichers import GitHubCommitEnricher
from mineflow.providers import GitHubProvider

provider = GitHubProvider("owner", "repo", ref="main")
miner = Miner(provider.repository, provider, collectors=github_collectors())
miner.register_enricher("commits", "changed_files", GitHubCommitEnricher())

result = miner.collect(
    CollectionRequest(
        "commits",
        filters={"op": "startswith", "field": "subject", "value": "refactor:"},
        include=["changed_files"],
        fields=["sha", "subject", "changed_files"],
    )
)
print(result.status.value, result.manifest.record_count)
result.export("results/commits.json")
```

O diretório `results/` precisa existir. A URL base é `https://api.github.com`. O token explícito `token=` tem prioridade sobre `GITHUB_TOKEN`. `use_env_token=False` desativa a leitura da variável. Sem token, a visibilidade e o orçamento da API são os de um usuário anônimo. Para conteúdo privado, configure permissões mínimas de leitura conforme os endpoints utilizados. O token segue somente no cabeçalho de autorização para a origem esperada. URLs com credenciais ou parâmetros de autenticação e todos os redirecionamentos são recusados, inclusive após renomeações de repositório. A verificação TLS usa a configuração padrão do Python. O transporte padrão usa `http.client` diretamente e não consome proxies do ambiente.

## Recursos, parâmetros e campos

Use `GitHubCollector(resource)` para instalar apenas os coletores desejados ou `github_collectors()` para uma instância independente de todos eles. A coluna de rota é relativa a `/repos/{owner}/{repo}`.

| Recurso e rota GET | Parâmetros do recurso | Dados normalizados disponíveis |
| --- | --- | --- |
| `commits` · `/commits` | `ref` no provedor | `sha`, `message`, `subject`, nomes, e-mails e datas de autor e committer, contas GitHub, pais, `is_merge` e URLs. |
| `issues` · `/issues` | `state` e `since` | ID, número, título, corpo, estado, datas, autor, labels, responsáveis, contagem de comentários e URLs. A presença da chave `pull_request` exclui entradas de PR. |
| `pull_requests` · `/pulls` | `state` | Identificação, título, corpo, estado, autor, datas, dados de merge, branches de origem e destino, e links da issue, diff e patch, quando fornecidos. |
| `releases` · `/releases` | — | ID, nome, tag, referência-alvo, autor, corpo, datas, indicadores de pré-release e rascunho e URLs. |
| `tags` · `/tags` | — | Nome, referência de commit e links. |
| `branches` · `/branches` | `protected` booleano | Nome, proteção quando informada e referência de commit. |
| `issue_comments` · `/issues/{number}/comments` | `number` obrigatório e `since` | ID, corpo, autor, datas, URLs e número da issue. |
| `pull_request_comments` · `/issues/{number}/comments` | `number` obrigatório e `since` | Mesmos campos de discussão, com número do PR. |
| `pull_request_review_comments` · `/pulls/{number}/comments` | `number` obrigatório e `since` | Além de corpo e autor, inclui caminho, trecho do diff, IDs de commits e revisão, vínculo de resposta e posições disponíveis. |

Forneça os parâmetros da tabela em `CollectionRequest(parameters={...})`. `state` aceita `open`, `closed` ou `all` e tem padrão `all`. `since` exige `YYYY-MM-DDTHH:MM:SSZ`. `number` é inteiro positivo, e os coletores de discussão verificam se ele identifica uma issue ou um PR conforme o recurso. Comentários em linhas de código usam o endpoint de revisão. Entradas opcionais omitidas ficam ausentes e valores nulos permanecem nulos. As datas de commits são as representações da API, sem reconstrução do deslocamento original do Git. A disponibilidade dos demais campos depende do endpoint e das permissões. [Commits](https://docs.github.com/en/rest/commits/commits?apiVersion=2026-03-10) · [Issues](https://docs.github.com/en/rest/issues/issues?apiVersion=2026-03-10) · [Pull requests](https://docs.github.com/en/rest/pulls/pulls?apiVersion=2026-03-10) · [Releases](https://docs.github.com/en/rest/releases/releases?apiVersion=2026-03-10) · [Branches](https://docs.github.com/en/rest/branches/branches?apiVersion=2026-03-10) · [Tags](https://docs.github.com/en/rest/repos/repos?apiVersion=2026-03-10#list-repository-tags) · [Discussões](https://docs.github.com/en/rest/issues/comments?apiVersion=2026-03-10) · [Comentários de revisão](https://docs.github.com/en/rest/pulls/comments?apiVersion=2026-03-10)

A primeira consulta de commits fixa o SHA. A listagem usa esse SHA e exige que ele seja o primeiro commit retornado. Uma resposta vazia na resolução padrão ou o conflito explicitamente sinalizado pelo GitHub como repositório Git vazio devolve `EMPTY`. Uma referência explícita inválida gera falha. Issues, PRs, comentários, tags, branches e releases são inventários mutáveis e deixam a revisão global ausente. Os SHAs que vierem em campos individuais continuam disponíveis.

`parameters` são opções enviadas à API. `filters` são filtros locais e rodam antes do enriquecimento e da projeção. O lote completo passa pela validação antes da primeira requisição. Cada solicitação GitHub possui sessão, contadores e orçamento próprios, inclusive em lotes mistos. Provedores que implementam o contrato original conservam sua resolução compartilhada.

## Limites, paginação e erros

| Opção de `GitHubProvider` | Padrão |
| --- | --- |
| `timeout` | 15 segundos de timeout de I/O da conexão |
| `max_response_bytes` | 8 MiB por corpo, antes da decodificação |
| `max_attempts` | 3 por GET |
| `backoff` | 1 segundo como base exponencial |
| `max_wait` | 120 segundos acumulados de espera por solicitação |
| `max_requests` | 250 tentativas HTTP por solicitação, incluindo retries, resolução e enriquecimento |
| `per_page`, `max_pages`, `max_records` | 100, 100 e 10.000, respectivamente |

A paginação segue `rel="next"`. Valida origem, rota, página consecutiva e parâmetros. Na listagem de issues, o GitHub pode incluir o cursor de avanço `after` junto de `page`. A sessão aceita esse cursor com formato limitado, rejeita repetições e mantém sua continuidade. Uma rota canônica `/repositories/{id}/...` só é usada após verificar o ID do repositório com o endpoint de metadados. Registros repetidos são identificados por SHA, ID ou nome conforme o recurso. A execução preserva a primeira ocorrência, contabiliza as repetições e marca incompletude. Limites e falhas preservam registros válidos em `PARTIAL`. Uma falha sem registros aceitos gera `FAILED`. Recursos mutáveis podem mudar entre páginas, inclusive sem duplicatas observáveis. O limite de registros é aplicado às identidades da API antes de filtros locais e da distinção de PRs no endpoint de issues. O limite de páginas também é aplicado por listagem de arquivos de um commit. [Paginação REST](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api?apiVersion=2026-03-10)

Para 403 ou 429 com sinais de rate limit, o cliente usa `Retry-After` e, quando o orçamento primário está esgotado, `X-RateLimit-Reset`. Sem indicação de prazo, aguarda pelo menos 60 segundos se houver orçamento. Falhas de rede e 408, 500, 502, 503 e 504 podem ser repetidas com backoff. 401, 404 e 403 sem sinal de limitação são distinguidos e propagados ao resultado sem retry. Um 404 pode esconder conteúdo privado. Erros TLS falham sem retry. O manifesto registra tentativas, esperas, páginas, duplicatas, limites e falhas sem copiar cabeçalhos de autenticação, tokens ou corpos HTTP. O timeout é de I/O do socket, e os limites de espera e requisições são independentes dele. [Rate limits da API REST](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api?apiVersion=2026-03-10)

## Enriquecimento e rastreabilidade

`GitHubCommitEnricher` executa apenas nos commits aceitos e oferece `changed_files` e `patches` pelo endpoint JSON do SHA. `changed_files` contém caminho e, quando fornecidos, status, nome anterior, SHA, contagens de linhas e URL do blob. `patches` expõe fragmentos por caminho com estados `reported_unverified`, `not_provided` ou `malformed`. A presença de fragmentos não confirma completude. Por isso, um conjunto não vazio de patches é registrado como incompleto. O teto oficial de 3.000 arquivos é sinalizado mesmo se o GitHub não devolver continuação. Nenhum patch remoto representa um diff integral verificado. Snapshots integrais são coletados pelo Git local. [Limites de arquivos e media types](https://docs.github.com/en/rest/commits/commits?apiVersion=2026-03-10#get-a-commit)

A exportação usa os mesmos leitores e formatos da etapa local. `source_metadata` guarda endpoint, versão REST, parâmetros efetivos, contadores e limites. É separada do filtro local registrado na solicitação. A aplicação consumidora deve tratar respostas, patches, textos e e-mails como dados que podem conter informações sensíveis.

## Exemplos executáveis

```bash
mkdir -p results
python examples/github_collect.py owner/repo commits --ref main --prefix refactor: --files --output results/github-commits.json
python examples/github_collect.py owner/repo issues --state all --output results/github-issues.csv
python examples/github_collect.py owner/repo pull_requests --output results/github-pulls.json
python examples/github_collect.py owner/repo releases --output results/github-releases.json
python examples/github_collect.py owner/repo pull_request_review_comments --number 2
python examples/github_collect.py demo/repo commits --offline-demo --files
```

## Mineração avançada

A versão 0.3.0 acrescenta `Miner.from_github("owner/repo")`, o [coletor genérico `raw`](raw-endpoints.md) para rotas autorizadas e [recursos de evidência](relationships.md) para commits de PRs e PRs associados a commits.
