# Demonstração acadêmica de reuso

A MineFlow fornece coleta, filtragem, enriquecimento sob demanda, história, composição e exportação. As aplicações em `applications/` consomem a API publicada e acrescentam métricas ou decisões específicas do domínio. Python e a biblioteca padrão atendem às necessidades dos consumidores. Git CLI é requisito das aplicações locais e das fixtures; GitHub é fonte para as consultas remotas reais. A fixture usa repositórios temporários e transporte HTTP simulado.

| Aplicação | Componentes reutilizados | Variabilidade e lógica da aplicação | Limitação |
| --- | --- | --- | --- |
| [Commit Analytics](../applications/commit_analytics/README.md) | Miner, CommitCollector, filtros, projeção, intervalos, manifesto, exportadores | Período, revisão, grupos de autoria e prefixos | Nome não identifica univocamente uma pessoa |
| [Repository Churn](../applications/repository_churn/README.md) | Provedor Git local, commits, changed_files, file_history, exportadores | Caminhos, extensões, ranking de volume conhecido | Linhas indisponíveis e renomeações ambíguas |
| [Issue Analytics](../applications/issue_analytics/README.md) | Provedor GitHub, issues e comentários, filtros temporais, exportadores | Coorte de abertura, estado, agrupamentos e tempos decorridos | Comentários incompletos e datas ausentes |
| [Release Analytics](../applications/release_analytics/README.md) | GitHub, releases e tags, join_results, filtros, exportadores | Período, intervalos publicados e associação por nome exato | Tags sem publicação e datas ausentes |
| [Traceability Analyzer](../applications/traceability/README.md) | Git local e GitHub, commits, PRs, issues, comentários, snapshots, referências, composição | SHA, identidade declarada, janelas e evidência textual | Associação disponível não estabelece causalidade |
| [GoF Research](../applications/gof_research/README.md) | Coleta, filtros, diffs, snapshots, associação, file_history, observe_history, manifestos, exportadores | Seleção, detector AST, revisão e codificação manual | Observer em Python é indício; método precisa de validação humana |

**Facade** aparece em `Miner`; **Adapter**, em Git local e GitHub; **Strategy**, nos exportadores intercambiáveis via contrato. A aplicação científica usa um ponto de extensão para detectores estáticos. O pacote da biblioteca não importa as aplicações. O wheel leva apenas a biblioteca; o sdist inclui os consumidores, seus guias e testes para reprodução.

```bash
mkdir -p results
python -m applications.demonstrate results/demonstration
python -m pytest -ra
```

A demonstração verifica que os componentes reutilizados preservam estados, revisões e proveniência em domínios diferentes. A mesma exportação protege destinos e serializa resultados das seis aplicações. A reutilização também exige lidar explicitamente com dados ausentes, parcialidade e diferenças entre observação, inferência e decisão humana. A matriz é qualitativa e não estima economia de código, esforço ou custo.

## Verificação da versão 0.4.0

A suíte de referência passou com 426 testes em Python 3.14.2 e Git 2.56.0, incluindo os 405 testes existentes. A demonstração executou as cinco aplicações descritivas e o fluxo científico sintético. O exemplo científico gerou três registros de candidatura ou triagem, uma decisão sintética de confirmação, uma observação indisponível e um intervalo de ausência delimitada. Esses resultados verificam o software. A coleta e a revisão científicas reais continuam pendentes.

## Evidência por consumidor na entrega 1.0.0

Cada comando abaixo supõe `mkdir -p results` e um destino livre. Os números indicam linhas de saída da fixture e podem incluir agregações, registros e metadados. A coluna de extensão identifica os pontos usados, inclusive a injeção de transporte somente nas demonstrações remotas.

| Consumidor e código | Ponto de extensão ou configuração em uso | Comando offline | Saída |
| --- | --- | --- | --- |
| [Commit Analytics](../applications/commit_analytics/__init__.py) | Filtro temporal e projeção na solicitação | `python -m applications.commit_analytics --demo --output results/commits.json` | `complete`, 11 linhas |
| [Repository Churn](../applications/repository_churn/__init__.py) | Seleção de `changed_files` e parâmetros de intervalo Git | `python -m applications.repository_churn --demo --output results/churn.json` | `complete`, 9 linhas |
| [Issue Analytics](../applications/issue_analytics/__init__.py) | Parâmetros de issues, seleção de comentários e transporte simulado | `python -m applications.issue_analytics --demo --output results/issues.json` | `complete`, 6 linhas |
| [Release Analytics](../applications/release_analytics/__init__.py) | Chaves de associação, janela de publicação e transporte simulado | `python -m applications.release_analytics --demo --output results/releases.json` | `complete`, 8 linhas |
| [Traceability Analyzer](../applications/documentary.py) | Composição, chaves e fontes de evidência, transporte simulado | `python -m applications.traceability --demo --output results/trace.json` | `complete`, 11 linhas |
| [GoF Research](../applications/gof_research/__init__.py) | Predicado de seleção, enriquecimentos, observador do consumidor, detector substituível na aplicação e transporte simulado | `python -m applications.gof_research --demo --output results/gof-demo` | 3 registros de triagem, 1 confirmação simulada, 12 registros documentais e RQ2 `partial` por uma observação indisponível |

As aplicações importam `mineflow` e `mineflow.http.HTTPResponse`. Chamam métodos públicos dos objetos recebidos, como `collect` e `export`. A infraestrutura compartilhada está em [CLI](../applications/cli.py), [proveniência](../applications/common.py), [fixtures](../applications/demo.py) e [coleta documental](../applications/documentary.py). O código de rastreabilidade expõe sua função em [traceability](../applications/traceability/__init__.py).
