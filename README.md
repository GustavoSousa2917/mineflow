# MineFlow

**Mine. Transform. Discover.**

MineFlow 1.0.0 é uma biblioteca Python para mineração de repositórios de software. Ela reúne coleta, filtragem, enriquecimento e exportação em uma API comum, para que aplicações possam analisar registros de Git local e GitHub sem implementar a leitura de objetos Git ou a paginação REST.

O projeto foi desenvolvido para o Trabalho 2, Opção B — Framework ou Biblioteca, da disciplina QXD0068 — Reuso de Software, na UFC Campus Quixadá.

## Instalação

Requer Python 3.10 ou superior. Para o provedor local e as demonstrações, disponibilize o Git CLI no `PATH`. Para consultas reais ao GitHub, é necessário acesso HTTPS. O pacote usa apenas a biblioteca padrão em execução.

A partir do código disponível no GitHub:

```bash
python -m pip install "git+https://github.com/GustavoSousa2917/mineflow.git"
```

O comando acima instala a revisão disponibilizada pelo repositório remoto. Para usar o checkout da entrega 1.0.0, gere os artefatos a partir desse checkout com `python -m build` e instale o wheel:

```bash
python -m pip install dist/mineflow-1.0.0-py3-none-any.whl
python -c "import mineflow; print(mineflow.__version__)"
```

A ferramenta `build` é um requisito apenas para quem gera a distribuição. [API e distribuição](docs/mvp.md)

## Primeiros passos

**Git local**

```python
from mineflow import Miner

miner = Miner.from_git("/caminho/do/repositorio", ref="HEAD")
result = miner.collect("commits", fields=["sha", "subject"])
print(result.status.value, result.manifest.revision, len(result.records))
```

**GitHub**

```python
from mineflow import Miner

miner = Miner.from_github("octocat/Hello-World")
result = miner.collect("issues", fields=["number", "title", "state"])
print(result.status.value, len(result.records))
```

`GITHUB_TOKEN` é opcional e fica no ambiente. A integração usa GET, paginação limitada e tentativas controladas. [Recursos e autenticação](docs/github.md)

### Filtrar, enriquecer e exportar

```python
from pathlib import Path

from mineflow import Miner

miner = Miner.from_git("/caminho/do/repositorio")
result = miner.collect(
    "commits",
    filters={"op": "startswith", "field": "message", "value": "refactor:"},
    include=["diff", "source_before", "source_after"],
    fields=["sha", "subject", "diff", "source_before", "source_after"],
)
Path("results").mkdir(exist_ok=True)
result.export("results/commits.json")
result.export("results/commits.csv")
```

A coleta filtra antes de executar os enriquecimentos de `include`. A projeção `fields` escolhe o que será devolvido. JSON incorpora o manifesto e CSV o grava em arquivo auxiliar por padrão. Destinos existentes são preservados. [Filtros](docs/filters.md) · [Enriquecimento](docs/enrichment.md) · [Snapshots](docs/source-snapshots.md) · [Exportação](docs/exporting.md)

### Endpoints e evidências

```python
from mineflow import Miner

miner = Miner.from_github("octocat/Hello-World", raw_routes=["contributors"])
result = miner.collect("raw", parameters={"endpoint": "contributors"})
```

Cada rota genérica deve ser autorizada para o repositório configurado. `join_results` e `compose_results` associam ou reúnem coletas preservando os manifestos. `textual_references`, `time_window` e `temporal_evidence` distinguem evidências textuais e temporais. `file_history` consulta alterações locais por primeiros pais, e `observe_history` aplica critérios de observação que a aplicação fornece. [Rotas autorizadas](docs/raw-endpoints.md) · [Relacionamentos](docs/relationships.md) · [Histórico](docs/history.md)

## Arquitetura e aplicações

`Miner` atua como **Facade**. Os provedores Git local e GitHub atuam como **Adapter**. Os exportadores JSON e CSV implementam **Strategy** pelo contrato `Exporter`. A composição explícita aceita provedores, coletores e enriquecedores próprios, com registro por instância. [Arquitetura e diagramas](docs/architecture.md) · [Exemplo de extensão](examples/custom_collector.py)

As aplicações demonstrativas cobrem atividade de commits, churn, issues, releases e rastreabilidade. A aplicação científica independente reúne evidências e apoia a revisão humana de candidatos a padrões GoF. A demonstração utiliza dados sintéticos, e a pesquisa empírica permanece pendente. [Aplicações](applications/README.md) · [GoF Research](applications/gof_research/README.md) · [Roteiro offline](docs/demo.md)

## Testes e documentação

No checkout do projeto:

```bash
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -ra
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m pip check
```

- [Requisitos e roadmap](docs/requirements.md) · [Roadmap](docs/roadmap.md) · [Changelog](CHANGELOG.md)
- [Evidências acadêmicas](docs/academic-evidence.md) · [Matriz de reuso](docs/reuse-demonstration.md) · [Métricas reproduzíveis](docs/reuse-metrics.md)

## Limitações

Os resultados são materializados em memória. Repositórios shallow e objetos Git ausentes podem limitar o histórico e os enriquecimentos. A paginação remota pode atravessar mudanças na fonte. No histórico por primeiros pais, a continuidade de caminhos depende da detecção de renomeações do Git. O manifesto indica resultados parciais e limites conhecidos. Patches, mensagens e snapshots podem conter segredos ou dados pessoais e exigem controle de acesso antes de compartilhamento. A publicação sem sobrescrita requer um sistema de arquivos que suporte hard links.

## Licença

[MIT](LICENSE)
