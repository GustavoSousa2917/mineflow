# API e distribuição da versão 1.0.0

O fluxo local cobre coleta de commits, filtros, enriquecimento, projeção, manifestos e exportação. O pacote requer Python 3.10 ou superior e usa apenas a biblioteca padrão em execução. O fluxo Git requer o Git CLI. As extensões sintéticas e a exportação de resultados materializados funcionam de forma independente do Git.

## API pública

| Importação | Uso |
| --- | --- |
| `mineflow.Miner` | Recebe repositório público, provedor e coletores. Usa `register_collector`, `register_enricher`, `collect` e `collect_many`. |
| `mineflow.CollectionRequest` | Define recurso, campos, filtro e enriquecimentos explícitos. |
| `mineflow.CollectionResult` | Expõe registros, estado, manifesto, `export` e `export_manifest`. |
| `mineflow.ExecutionManifest` | Registra revisão, parâmetros, estado, contagens e proveniência. |
| `mineflow.CollectionStatus` | Estados `COMPLETE`, `EMPTY`, `PARTIAL` e `FAILED`. |
| `mineflow.Provider`, `ContextProvider`, `Collector`, `Enricher`, `Exporter`, `RecordFilter` | Contratos de extensão e tipo de filtro. |
| `mineflow.CollectionContext`, `CollectionFailure`, `Enrichment`, `EnrichmentAttempt` | Dados intercambiados pelos contratos e pelo manifesto. |
| `mineflow.providers.LocalGitProvider` | Resolve uma revisão Git local e lê o banco de objetos. |
| `mineflow.collectors.CommitCollector` | Normaliza os commits alcançáveis da revisão. |
| `mineflow.enrichers.CommitEnricher` | Oferece `diff`, `changed_files`, `source_before` e `source_after`. |
| `mineflow.JSONExporter`, `CSVExporter` | Estratégias oficiais para exportação de resultados. |
| `mineflow.MineFlowError` | Base das exceções esperadas de configuração, coleta e exportação. |

O identificador passado ao `Miner` pode ser um nome público, enquanto o caminho privado permanece no provedor. O exemplo a seguir separa esses valores e produz um JSON com manifesto e um CSV de intercâmbio com manifesto auxiliar.

```python
from pathlib import Path

from mineflow import CollectionRequest, CSVExporter, Miner
from mineflow.collectors import CommitCollector
from mineflow.enrichers import CommitEnricher
from mineflow.providers import LocalGitProvider

output = Path("results")
output.mkdir(exist_ok=True)

miner = Miner(
    "meu-repo",
    LocalGitProvider("/caminho/do/repo", ref="HEAD"),
    collectors={"commits": CommitCollector()},
)
enricher = CommitEnricher(source_extensions=[".py"])
miner.register_enricher("commits", enricher.names, enricher)

result = miner.collect(
    CollectionRequest(
        "commits",
        filters={"op": "startswith", "field": "subject", "value": "refactor:"},
        include=["changed_files", "source_before", "source_after"],
        fields=["sha", "subject", "changed_files", "source_before", "source_after"],
    )
)
print(result.status.value, result.manifest.record_count)
print(result.export(output / "commits.json"))
print(result.export(output / "commits.csv", exporter=CSVExporter(mode="interchange")))
```

## GitHub, composição e histórico

`Miner.from_git` e `Miner.from_github` montam os componentes oficiais. `CollectionRequest.parameters` envia parâmetros da fonte. O filtro local continua em `filters`. `RequestProvider` vincula uma solicitação validada a um `RequestSession`, responsável pela resolução e pelos metadados daquela sessão.

- `mineflow.providers.GitHubProvider`, `mineflow.collectors.GitHubCollector` e `github_collectors()`, e `mineflow.enrichers.GitHubCommitEnricher` permitem composição explícita do fluxo remoto. [GitHub REST](github.md)
- `compose_results` agrupa resultados, `join_results` associa registros, `textual_references` registra menções, e `time_window` e `temporal_evidence` expressam evidência temporal. [Relacionamentos](relationships.md)
- `file_history` consulta primeiros pais, e `observe_history` aplica uma função do consumidor que devolve `Observation`. [Histórico](history.md)
- `mineflow.http.HTTPClient` e `HTTPTransport` compõem o transporte HTTPS usado pelo adaptador. Testes injetam respostas sintéticas.

## Distribuição local

Instale a ferramenta `build` em um ambiente de desenvolvimento ou de empacotamento. O comando seguinte gera wheel e sdist em `dist/` para validação local.

```bash
python -m build
python -m venv .venv-consumo
.venv-consumo/bin/python -m pip install dist/mineflow-1.0.0-py3-none-any.whl
.venv-consumo/bin/python -m pip check
```

O sdist inclui a biblioteca, documentação técnica, exemplos, testes da biblioteca e fixtures de integração. O wheel distribui apenas a biblioteca. Pode ser instalado com `pip install dist/mineflow-1.0.0.tar.gz` em outro ambiente. A etapa de build da distribuição fonte requer o backend declarado em `pyproject.toml`. As ferramentas de empacotamento são separadas das dependências de execução.

## Limites

O fluxo Git local funciona sem rede. O provedor GitHub usa a API REST. O Git CLI, os objetos disponíveis localmente, o volume de resultados materializados e os limites de cada enriquecimento determinam a capacidade de coleta. A exportação publica arquivos individualmente e requer um sistema de arquivos com suporte a hard links para a política sem sobrescrita. Patches e snapshots exigem cuidado no armazenamento. Outras fontes e processamento integral em streaming estão fora do escopo desta versão.

- [GitHub REST](github.md)
- [Arquitetura](architecture.md)
- [Exportação](exporting.md)
- [Histórico de mudanças](../CHANGELOG.md)
