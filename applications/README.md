# Aplicações consumidoras

As seis aplicações são scripts Python independentes do pacote distribuído. Execute com Python ≥ 3.10 e com a MineFlow instalada. Git CLI é necessário para as análises locais e para criar a fixture sintética. A integração real com GitHub usa a autenticação e os limites da API pública da MineFlow. A demonstração usa transporte simulado e ignora credenciais de ambiente.

```bash
mkdir -p results
python -m applications.demonstrate results/demonstration
```

O diretório da demonstração precisa ser novo. Cada aplicação aceita `--help`. Fora do modo de demonstração, crie os diretórios de saída antes de executar. Destinos existentes são preservados. As aplicações descritivas exportam JSON ou CSV conforme a extensão. O fluxo científico usa JSON. Os códigos de saída são 0 para coleta completa ou vazia, 1 para saída parcial ou falha registrada e 2 para configuração ou escrita inválida. O comando conjunto espera deliberadamente uma saída RQ2 parcial e a considera parte da demonstração válida.

| Aplicação | Comando individual offline | Foco |
| --- | --- | --- |
| [Commit Analytics](commit_analytics/README.md) | `python -m applications.commit_analytics --demo --output results/commits.json` | Períodos, autores e prefixos |
| [Repository Churn](repository_churn/README.md) | `python -m applications.repository_churn --demo --output results/churn.csv` | Mudanças, linhas e histórico de arquivos |
| [Issue Analytics](issue_analytics/README.md) | `python -m applications.issue_analytics --demo --output results/issues.json` | Estados, tempos decorridos, labels e comentários |
| [Release Analytics](release_analytics/README.md) | `python -m applications.release_analytics --demo --output results/releases.json` | Publicações, tags e intervalos |
| [Traceability Analyzer](traceability/README.md) | `python -m applications.traceability --demo --output results/trace.json` | Associações da API, menções e evidência temporal |
| [GoF Research](gof_research/README.md) | `python -m applications.gof_research --demo --output results/gof-demo` | Candidatos, revisão humana e evidências de RQ1–RQ3 |

Os resultados sintéticos ilustram o funcionamento. Para ver como separar biblioteca, código consumidor e configuração, consulte a [matriz de reuso](../docs/reuse-demonstration.md).
