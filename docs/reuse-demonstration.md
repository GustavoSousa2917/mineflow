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
