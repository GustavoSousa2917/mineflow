# Métricas verificáveis de reuso

Inventário da entrega MineFlow 1.0.0. As unidades são arquivos Python, identificadores de recurso, contratos estruturais, casos de teste e linhas. Os valores descrevem o código entregue e servem para reprodução da auditoria.

## Inventário

| Indicador | Valor | Critério |
| --- | ---: | --- |
| Módulos da biblioteca | 26 | Arquivos `.py` em `src/mineflow/`, incluindo `__init__.py`. |
| Provedores oficiais | 2 | `LocalGitProvider` e `GitHubProvider`. |
| Recursos de coleta distintos | 12 | 11 recursos específicos e o seletor genérico `raw` no GitHub. Git local oferece `commits`, já contado nesse conjunto. São 13 pares provedor–recurso. Uma rota aprovada de `raw` não cria outro identificador de recurso. |
| Exportadores oficiais | 2 | `JSONExporter` e `CSVExporter`. As opções de CSV compartilham a mesma classe. |
| Aplicações consumidoras | 6 | Módulos executáveis em `applications/`. |
| Contratos reutilizáveis | 8 | Sete protocolos em `contracts.py` e o protocolo `HTTPTransport`. `RecordFilter` é um alias de tipos. |
| Casos de teste coletados | 426 | `pytest --collect-only` conta cada instância parametrizada uma vez. |

## Linhas por componente

Linhas físicas incluem espaços em branco, comentários e docstrings. Linhas de código são linhas físicas cobertas por tokens significativos do Python, incluindo strings que representam dados, como o código sintético da fixture. Linhas de documentação são linhas físicas em Markdown. Essas contagens medem volume, sem inferir qualidade, produtividade, custos ou economia.

| Grupo | Arquivos Python | Linhas físicas | Linhas de código |
| --- | ---: | ---: | ---: |
| Biblioteca | 26 | 5.033 | 4.393 |
| Commit Analytics | 2 | 52 | 45 |
| Repository Churn | 2 | 107 | 98 |
| Issue Analytics | 2 | 84 | 78 |
| Release Analytics | 2 | 49 | 42 |
| Traceability Analyzer | 2 | 6 | 3 |
| GoF Research | 4 | 880 | 819 |
| Infraestrutura compartilhada das aplicações | 6 | 669 | 610 |

Os módulos específicos são contados nos seus próprios diretórios. A CLI, as fixtures, a proveniência e a lógica documental compartilhada entre Traceability e GoF são contabilizadas uma vez na infraestrutura comum. O total baixo do diretório Traceability reflete essa organização. Testes e exemplos ficam fora das linhas da biblioteca e das aplicações. O Markdown é contado separadamente em `README.md`, `docs/` e `applications/`, excluindo esta página para evitar autorreferência. **1489** linhas físicas nesse recorte.

## Frequência de adoção

Cada aplicação conta uma vez por capacidade usada em seu fluxo real, inclusive quando passa por um módulo compartilhado. A coluna final soma as marcas. Uma fonte remota conta quando a aplicação usa `Miner.from_github`, inclusive com transporte simulado na demonstração. A coluna de relacionamentos inclui associação por chaves, menções ou evidências reunidas; a montagem de um manifesto agregado por si só fica na coluna de proveniência.

| Capacidade | Commit | Churn | Issue | Release | Traceability | GoF | Aplicações |
| --- | --- | --- | --- | --- | --- | --- | ---: |
| Fachada e coleta | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6 |
| Adaptador Git local | ✓ | ✓ | — | — | ✓ | ✓ | 4 |
| Adaptador GitHub | — | — | ✓ | ✓ | ✓ | ✓ | 4 |
| Filtros locais configuráveis | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6 |
| Projeção de campos | ✓ | ✓ | — | — | — | ✓ | 3 |
| Enriquecimento sob demanda | — | ✓ | — | — | ✓ | ✓ | 3 |
| Relacionamentos e evidências | — | — | — | ✓ | ✓ | ✓ | 3 |
| Histórico de arquivos | — | ✓ | — | — | — | ✓ | 2 |
| Observação longitudinal | — | — | — | — | — | ✓ | 1 |
| Manifestos e exportação | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6 |

A frequência mede adoção por aplicação, sem medir chamadas em produção. Verifique o código e os comandos na [matriz de reuso](reuse-demonstration.md).

## Reprodução

Execute na raiz do checkout com a biblioteca instalada. O script usa `ast` para identificar docstrings e `tokenize` para medir a união das linhas cobertas por tokens significativos. Para strings multilinha usadas como dados, conta todo o intervalo coberto pelo token.

```bash
python -m pytest --collect-only -q
python - <<'PY'
import ast
import io
import tokenize
from pathlib import Path

from mineflow import contracts
from mineflow.collectors import github_collectors

root = Path("applications")
groups = {"biblioteca": list(Path("src/mineflow").rglob("*.py"))}
groups.update({
    p.name: list(p.rglob("*.py")) for p in root.iterdir() if (p / "__main__.py").is_file()
})
groups["infraestrutura compartilhada"] = list(root.glob("*.py"))

def count(path):
    source = path.read_text(encoding="utf-8")
    docstrings = {
        (node.body[0].value.lineno, node.body[0].value.col_offset)
        for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
        and isinstance(node.body[0].value.value, str)
    }
    ignored = {"ENCODING", "NL", "NEWLINE", "INDENT", "DEDENT", "ENDMARKER", "COMMENT"}
    lines = set()
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if tokenize.tok_name[token.type] in ignored:
            continue
        if token.type == tokenize.STRING and token.start in docstrings:
            continue
        lines.update(range(token.start[0], token.end[0] + 1))
    return len(source.splitlines()), len(lines)

for name, files in groups.items():
    print(name, len(files), *(sum(values) for values in zip(*(count(p) for p in files))))
pages = [Path("README.md"), *Path("docs").rglob("*.md"), *root.rglob("*.md")]
print("Markdown", sum(
    len(p.read_text(encoding="utf-8").splitlines())
    for p in pages if p.name != "reuse-metrics.md"
))
print("Recursos GitHub", tuple(github_collectors()))
print("Protocolos do núcleo", sum(
    isinstance(node, ast.ClassDef)
    and any(isinstance(base, ast.Name) and base.id == "Protocol" for base in node.bases)
    for node in ast.parse(Path(contracts.__file__).read_text(encoding="utf-8")).body
))
PY
```
