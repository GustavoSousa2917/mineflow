
# MineFlow

**Mine. Transform. Discover.**

MineFlow é uma biblioteca Python reutilizável e extensível para mineração de repositórios de software. Ela oferece uma API comum para acessar dados do Git local e do GitHub, permitindo que aplicações se concentrem na análise, sem reimplementar a mineração.

## Funcionalidades

- Coleta de commits, issues, pull requests, comentários, releases, tags e branches, conforme a fonte.
- Filtragem de registros e seleção de campos.
- Enriquecimento com arquivos modificados, diffs e versões locais do código-fonte.
- Associação de resultados e consulta ao histórico local.
- Exportação JSON e CSV com manifesto de execução.
- Extensão por componentes personalizados.

## Instalação

Requer Python 3.10 ou superior e Git disponível no PATH. Não possui dependências Python obrigatórias de terceiros em tempo de execução.

```bash
python -m pip install "git+https://github.com/GustavoSousa2917/mineflow.git"
```

Caso já tenha clonado o projeto, execute na raiz do repositório:

```bash
python -m pip install .
```

Recomenda-se utilizar um ambiente virtual.

## Primeiros passos

### Git local

Informe o caminho de um repositório Git existente:

```python
from mineflow import Miner

miner = Miner.from_git("/caminho/do/repositorio")
result = miner.collect("commits")

print(result.status.value)
print(len(result.records))
```

### GitHub

Informe o proprietário e o nome do repositório:

```python
from mineflow import Miner

miner = Miner.from_github(
    "proprietario/repositorio",
    max_pages=1
)

result = miner.collect("commits")

print(result.status.value)
print(len(result.records))
```

A mineração remota requer conexão HTTPS e está sujeita aos limites da API do GitHub. O exemplo limita a coleta a uma página e pode retornar um resultado parcial.

A autenticação pode ser configurada pela variável de ambiente `GITHUB_TOKEN`.

### Filtragem e projeção

Utilizando o minerador local:

```python
result = miner.collect(
    "commits",
    filters={
        "op": "eq",
        "field": "is_merge",
        "value": True
    },
    fields=["sha", "subject"]
)
```

### Enriquecimento

O parâmetro `include` permite solicitar informações complementares. Para analisar um commit local, substitua `commit_sha` pelo seu SHA:

```python
result = miner.collect(
    "commits",
    filters={
        "op": "eq",
        "field": "sha",
        "value": commit_sha
    },
    include=[
        "diff",
        "changed_files",
        "source_before",
        "source_after"
    ]
)
```

A disponibilidade dos enriquecimentos depende da fonte e dos objetos Git disponíveis.

### Exportação

```python
if result.status.value in ("complete", "empty"):
    result.export("commits.json")
    result.export("commits.csv")
```

Os arquivos exportados incluem o manifesto de execução. Arquivos existentes são preservados por padrão.

## Resultados

Cada coleta retorna os registros obtidos e um manifesto com informações sobre a execução, configurações, falhas e limitações.

| Estado | Descrição |
| --- | --- |
| `complete` | Coleta concluída com registros. |
| `empty` | Coleta concluída sem registros correspondentes. |
| `partial` | Resultado incompleto, com registros preservados. |
| `failed` | Falha operacional sem registros. |

## Arquitetura e extensibilidade

A MineFlow utiliza uma arquitetura modular baseada em contratos e composição de componentes.

- **Facade:** a classe `Miner` simplifica o acesso às funcionalidades.
- **Adapter:** os provedores adaptam diferentes fontes de dados.
- **Strategy:** os exportadores permitem utilizar diferentes formatos de saída.

A biblioteca permite integrar provedores, coletores, enriquecedores e exportadores personalizados sem modificar seu núcleo.

## Estrutura do projeto

```text
mineflow/
├── src/mineflow/    # Código-fonte
├── tests/           # Testes automatizados
├── examples/        # Exemplos de utilização
├── docs/            # Documentação técnica
├── pyproject.toml   # Configuração do pacote
├── CHANGELOG.md     # Histórico de alterações
├── LICENSE          # Licença
└── README.md
```

## Exemplos

Após instalar a biblioteca, execute na raiz do projeto:

```bash
python examples/local_commits.py /caminho/do/repositorio
```

Para executar uma demonstração de extensibilidade:

```bash
python examples/custom_collector.py
```

Para demonstrar a integração com o GitHub utilizando dados sintéticos, sem acesso à rede:

```bash
python examples/github_collect.py demo/repo commits --offline-demo
```

Consulte o diretório [examples](examples/) para outros exemplos de utilização.

## Documentação

- [API e instalação](docs/mvp.md)
- [Arquitetura](docs/architecture.md)
- [Integração com GitHub](docs/github.md)
- [Filtragem](docs/filters.md)
- [Enriquecimento](docs/enrichment.md)
- [Versões do código-fonte](docs/source-snapshots.md)
- [Exportação](docs/exporting.md)
- [Relacionamentos](docs/relationships.md)
- [Histórico](docs/history.md)

## Testes

Com um ambiente virtual ativo, execute na raiz do projeto:

```bash
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

O projeto utiliza GitHub Actions para integração contínua e verificação automatizada.

## Limitações

- Os resultados são materializados em memória.
- A mineração local depende dos objetos Git disponíveis.
- A mineração remota está sujeita aos limites e à disponibilidade da API.
- Dados minerados podem conter informações sensíveis.
- A exportação sem sobrescrita requer suporte a hard links.

## Licença

Distribuído sob a licença [MIT](LICENSE).

