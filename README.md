# MineFlow

**Mine. Transform. Discover.**

Biblioteca Python em desenvolvimento para mineração de repositórios de software. A MineFlow foi iniciada por estudantes da Universidade Federal do Ceará (UFC), Campus Quixadá, na disciplina QXD0068 — Reuso de Software, para o Trabalho 2, Opção B — Framework ou Biblioteca.

A proposta é coletar, filtrar, normalizar, relacionar, transformar e exportar registros de fontes como Git local e serviços de hospedagem. Aplicações consumidoras definem suas próprias regras de domínio.

## Estado atual

A versão **0.1.0**, nesta etapa de fundação, oferece um pacote instalável para Python 3.10 ou superior, um atributo de versão e verificações de desenvolvimento. A fachada `Miner`, a coleta de commits, os filtros, as diferenças, a exportação e os manifestos estão planejados para a linha v0.1. A integração com GitHub e as demais fontes estão no [roadmap](docs/roadmap.md).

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
