# MineFlow

**Mine. Transform. Discover.**

Biblioteca Python em desenvolvimento para mineração de repositórios de software. A MineFlow foi iniciada por estudantes da Universidade Federal do Ceará (UFC), Campus Quixadá, na disciplina QXD0068 — Reuso de Software, para o Trabalho 2, Opção B — Framework ou Biblioteca.

A proposta é coletar, filtrar, normalizar, relacionar, transformar e exportar registros de fontes como Git local e serviços de hospedagem. Aplicações consumidoras definem suas próprias regras de domínio.

## Estado atual

A versão **0.1.0** disponibiliza o núcleo de coleta para Python 3.10 ou superior e a coleta básica de commits de repositórios Git locais. A fachada `Miner` recebe provedores e coletores fornecidos pelo consumidor. O núcleo coleta um recurso ou um lote, filtra, enriquece os registros aceitos sob demanda e projeta campos e devolve registros acompanhados de manifestos, inclusive quando a coleta termina vazia, parcial ou com falha.

O MVP local está consolidado. GitHub e outras fontes remotas permanecem no [roadmap](docs/roadmap.md).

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

## Visão da API futura

O exemplo abaixo descreve o uso pretendido após a integração com GitHub.

```python
from mineflow import Miner

miner = Miner(repository="angular/angular", source="github")
result = miner.collect(
    "commits",
    filters={"op": "startswith", "field": "subject", "value": "refactor:"},
    include=["diff", "changed_files"],
)
result.export("results.json")
```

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
- [Licença MIT](LICENSE)
