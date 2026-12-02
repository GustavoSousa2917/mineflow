# MineFlow

**Mine. Transform. Discover.**

Biblioteca Python em desenvolvimento para mineração de repositórios de software. A MineFlow foi iniciada por estudantes da Universidade Federal do Ceará (UFC), Campus Quixadá, na disciplina QXD0068 — Reuso de Software, para o Trabalho 2, Opção B — Framework ou Biblioteca.

A proposta é coletar, filtrar, normalizar, relacionar, transformar e exportar registros de fontes como Git local e serviços de hospedagem. Aplicações consumidoras definem suas próprias regras de domínio.

## Estado atual

A versão **0.1.0** disponibiliza o núcleo de coleta para Python 3.10 ou superior. A fachada `Miner` recebe provedores e coletores fornecidos pelo consumidor. O núcleo coleta um recurso ou um lote, projeta campos e devolve registros acompanhados de manifestos, inclusive quando a coleta termina vazia, parcial ou com falha.

Git local, GitHub, filtros, enriquecimento e exportação permanecem no [roadmap](docs/roadmap.md).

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

## Coleta com extensões próprias

O [exemplo executável](examples/custom_collector.py) usa um provedor em memória e um coletor de releases sintéticas. Execute-o a partir da raiz do checkout.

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

## Visão da API futura

O exemplo abaixo descreve o uso pretendido após a integração com GitHub.

```python
from mineflow import Miner

miner = Miner(repository="angular/angular", source="github")
result = miner.collect(
    "commits",
    filters={"prefix": "refactor:"},
    include=["diff", "changed_files"],
)
result.export("results.json")
```

A pesquisa **Quando os padrões de projeto são introduzidos? Um Estudo de Refatorações em Projetos Open Source** será conduzida por uma aplicação consumidora independente. As regras de evidência e de interpretação científica pertencem a essa aplicação.

- [Requisitos e prioridades](docs/requirements.md)
- [Arquitetura e contratos](docs/architecture.md)
- [Roadmap, histórias e critérios de aceitação](docs/roadmap.md)
- [Decisão arquitetural inicial](docs/decisions/0001-architecture.md)
- [Licença MIT](LICENSE)
