# MineFlow

**Mine. Transform. Discover.**

Biblioteca Python em desenvolvimento para mineração de repositórios de software. A MineFlow foi iniciada por estudantes da Universidade Federal do Ceará (UFC), Campus Quixadá, na disciplina QXD0068 — Reuso de Software, para o Trabalho 2, Opção B — Framework ou Biblioteca.

A proposta é coletar, filtrar, normalizar, relacionar, transformar e exportar registros de fontes como Git local e serviços de hospedagem. Aplicações consumidoras definem suas próprias regras de domínio.

## Estado atual

A versão **0.4.0** mantém o MVP local e a integração GitHub REST, incluindo rotas autorizadas, composição de evidências, consultas temporais e histórico Git. Seis aplicações consumidoras demonstram o reuso dessas capacidades. A fachada `Miner` compõe provedores e coletores, filtra registros, aplica enriquecimentos sob demanda, projeta campos e devolve resultados e manifestos exportáveis em JSON e CSV.

## Instalação e verificação

A partir de um checkout local, no Linux ou no GitHub Codespaces:

```bash
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -c 'import mineflow; print(mineflow.__version__)'
.venv/bin/python -m pytest
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
```

Para instalar somente a biblioteca, execute `.venv/bin/python -m pip install .` a partir da raiz do checkout.

## API rápida

```python
from mineflow import Miner, time_window

local = Miner.from_git("/caminho/repositorio")
commits = local.collect(
    "commits", fields=["sha", "subject", "changed_files"], include=["changed_files"]
)

github = Miner.from_github("octocat/Hello-World", raw_routes=["contributors"])
contributors = github.collect("raw", parameters={"endpoint": "contributors"})
issues = github.collect(
    "issues",
    filters=time_window("created_at", "2025-01-01T00:00:00Z", "2025-03-01T00:00:00Z"),
)
```

`include` solicita enriquecimentos e `fields` seleciona os campos retornados. Inclua `changed_files` também em `fields` para recebê-lo. Os atalhos coexistem com `Miner(repository, provider, collectors=...)`, `register_collector`, `register_enricher`, `CollectionRequest` e `collect_many`.

Use `join_results` para associar registros, `compose_results` para reunir resultados e `file_history` e `observe_history` para investigar mudanças históricas. Consulte os guias de [endpoints autorizados](docs/raw-endpoints.md), [relacionamentos](docs/relationships.md) e [histórico](docs/history.md).

## Coleta de commits de Git local

O provedor local requer o executável Git no `PATH`. O ambiente de referência utiliza Git 2.45 ou superior. Repositórios comuns, bare e worktrees são aceitos. O [exemplo executável](examples/local_commits.py) seleciona SHA e assunto e mostra os primeiros cinco registros, junto da revisão, do estado e da contagem total.

```bash
.venv/bin/python examples/local_commits.py /caminho/do/repositorio --ref HEAD
```

```python
from mineflow import CollectionRequest, Miner
from mineflow.collectors import CommitCollector
from mineflow.providers import LocalGitProvider

provider = LocalGitProvider("/caminho/do/repositorio", ref="main", timeout=30)
miner = Miner("meu-repositorio", provider, collectors={"commits": CommitCollector()})
result = miner.collect(
    CollectionRequest(
        "commits",
        fields=["sha", "subject"],
        filters={"op": "startswith", "field": "subject", "value": "refactor:"},
    )
)
print(result.status.value, result.manifest.revision, result.manifest.record_count)
```

O exemplo acima seleciona candidatos pelo prefixo do assunto. O manifesto distingue quantos registros foram examinados, aceitos e descartados. Consulte o [guia de filtros](docs/filters.md) para composição, operadores temporais e funções personalizadas.

O caminho é fornecido ao provedor, e o identificador público fornecido a `Miner` aparece no manifesto. Use um nome sem dados sensíveis. O timeout é aplicado a cada subprocesso Git. Consulte a [arquitetura](docs/architecture.md) para os campos, a ordem topológica, a semântica de revisão e o tratamento de históricos shallow.

## Enriquecimento sob demanda

O provedor local oferece patch textual, arquivos modificados e conteúdo histórico anterior e posterior com o enriquecedor `CommitEnricher`. Registre seus nomes em `Miner` e solicite-os explicitamente em `CollectionRequest.include`. A projeção em `fields` determina o que aparecerá no resultado. A documentação descreve as bases de comparação, os limites e os casos de indisponibilidade.

```bash
.venv/bin/python examples/enrich_commits.py /caminho/do/repositorio --ref HEAD --prefix refactor:
```

Consulte o [guia de enriquecimento](docs/enrichment.md) para a composição completa e a política de segurança.

Para resumir conteúdo histórico sem exibir o texto:

```bash
.venv/bin/python examples/source_snapshots.py /caminho/do/repositorio --ref HEAD --prefix refactor: --extension .py
```

- [Conteúdo histórico, seleção e limites](docs/source-snapshots.md)

## Coleta com extensões próprias

O [exemplo executável](examples/custom_collector.py) usa um provedor em memória e um coletor e um enriquecedor de releases sintéticas. Execute-o a partir da raiz do checkout.

```bash
.venv/bin/python examples/custom_collector.py
```

```python
from examples.custom_collector import MemoryProvider, ReleaseCollector
from mineflow import CollectionRequest, Miner

miner = Miner("demo", MemoryProvider(), collectors={"releases": ReleaseCollector()})
result = miner.collect(CollectionRequest("releases", fields=["name"]))

print(result.status.value)
print(dict(result.records[0]))
```

Use `register_collector(resource, collector)` para registrar extensões na instância e `collect_many([...])` para coletar vários recursos em ordem com a mesma revisão resolvida. `collect` e `collect_many` aceitam nomes de recursos e objetos `CollectionRequest`. Cada `CollectionResult` contém registros e um `ExecutionManifest` com UUID próprio.

Para escrever extensões, implemente `Provider` e `Collector`. Use `OperationalError` para falhas esperadas que devam aparecer como `FAILED` ou `PARTIAL`. Erros inesperados propagam. Consulte [arquitetura e contratos](docs/architecture.md) para os demais estados, a política de seleção e as limitações do manifesto.

## Exportação JSON e CSV

Use `result.export("results/commits.json")` para JSON com manifesto embutido ou `result.export("results/commits.csv")` para CSV com manifesto auxiliar. `result.export_manifest("results/execution.json")` grava apenas o manifesto. Crie o diretório de destino antes de executar. A API recusa sobrescrita por padrão.

```bash
mkdir -p results
.venv/bin/python examples/export_commits.py /caminho/do/repo results/commits.json --prefix refactor:
```

- [API, esquema e política de planilhas](docs/exporting.md)

## GitHub REST

```bash
mkdir -p results
.venv/bin/python examples/github_collect.py owner/repo issues --state all --output results/github-issues.json
.venv/bin/python examples/github_collect.py demo/repo commits --offline-demo --files
```

Defina `GITHUB_TOKEN` no ambiente quando precisar de autenticação. O modo offline usa dados sintéticos e ignora o token. Consulte o [guia GitHub](docs/github.md) para os recursos, parâmetros, permissões e limites de consistência.

A pesquisa **Quando os padrões de projeto são introduzidos? Um Estudo de Refatorações em Projetos Open Source** será conduzida por uma aplicação consumidora independente. As regras de evidência e de interpretação científica pertencem a essa aplicação.

- [MVP local, API e distribuição](docs/mvp.md)
- [Histórico de mudanças](CHANGELOG.md)
- [Requisitos e prioridades](docs/requirements.md)
- [Filtros](docs/filters.md)
- [Enriquecimento](docs/enrichment.md)
- [Arquitetura e contratos](docs/architecture.md)
- [Roadmap, histórias e critérios de aceitação](docs/roadmap.md)
- [Decisão arquitetural inicial](docs/decisions/0001-architecture.md)
- [Decisão sobre o Git CLI](docs/decisions/0002-local-git-cli.md)
- [Decisão sobre enriquecimento sob demanda](docs/decisions/0003-on-demand-enrichment.md)
- [Decisão sobre leitura de blobs históricos](docs/decisions/0004-historical-blobs.md)
- [Decisão sobre exportação e publicação](docs/decisions/0005-export-publication.md)
- [Decisão sobre a integração GitHub](docs/decisions/0006-github-rest.md)
- [Licença MIT](LICENSE)

## Aplicações consumidoras

As aplicações e a demonstração offline ficam em [applications](applications/README.md). A [matriz de reuso](docs/reuse-demonstration.md) mostra o que cada consumidor reutiliza e quais regras mantém em seu próprio domínio. A aplicação científica auxilia a investigação e a revisão humana, sem apresentar resultados empíricos.
