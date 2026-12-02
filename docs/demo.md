# Demonstração offline em cerca de três minutos

Execute na raiz do checkout com Git no `PATH`. Prepare a instalação antes da apresentação para evitar o download do backend. Use o wheel entregue ou um ambiente em que o checkout 1.0.0 já esteja instalado.

## 0:00–0:30 · Confirmar a instalação

```bash
python -c "import mineflow; print(mineflow.__version__)"
```

A saída esperada é `1.0.0`. Se usar o ambiente local de desenvolvimento, substitua `python` por `.venv/bin/python` nos comandos.

## 0:30–2:00 · Coleta, filtro, diff, snapshots e exportação

```bash
mkdir -p results
export MINEFLOW_DEMO_DIR="$(mktemp -d "$PWD/results/demo.XXXXXX")"
python - <<'PY'
import os
from pathlib import Path

from applications.demo import fixture
from mineflow import Miner

output = Path(os.environ["MINEFLOW_DEMO_DIR"])
with fixture() as (path, _, sha, _, _):
    miner = Miner.from_git(path, ref=sha)
    all_commits = miner.collect("commits", fields=["sha", "subject"])
    result = miner.collect(
        "commits",
        filters={"op": "startswith", "field": "message", "value": "refactor:"},
        include=["diff", "source_before", "source_after"],
        fields=["sha", "subject", "diff", "source_before", "source_after"],
    )
    record = result.records[0]
    print("commits", len(all_commits.records), "selecionados", len(result.records))
    print("diff disponível", bool(record["diff"]))
    for side in ("source_before", "source_after"):
        print(side, record[side][0]["state"])
    result.export(output / "commits.json")
    result.export(output / "commits.csv")
PY
ls "$MINEFLOW_DEMO_DIR"
```

A revisão sintética tem dois commits, dos quais um começa com `refactor:`. O diff está disponível, e os dois snapshots têm estado `available`. O diretório contém `commits.json`, `commits.csv` e `commits.manifest.json`. Mostre os nomes e a presença de proveniência; o roteiro imprime apenas o resumo.

## 2:00–3:00 · Duas aplicações da mesma biblioteca

```bash
python -m applications.repository_churn --demo --output "$MINEFLOW_DEMO_DIR/churn.json"
python -m applications.issue_analytics --demo --output "$MINEFLOW_DEMO_DIR/issues.json"
```

Repository Churn informa `complete 9`, com linhas de agregação e evidências Git. Issue Analytics informa `complete 6`, com métricas de issues e comentários vindos do transporte simulado. Os totais são de linhas exportadas das fixtures. Destaque o uso da mesma fachada, dos manifestos e do exportador nas duas aplicações.

## Alternativa

Se a instalação falhar na apresentação, use o ambiente preparado previamente com o wheel. Se o Git ou a execução dos comandos falhar, abra os JSONs gerados no ensaio e mostre os registros, os manifestos e a distinção dos estados. É possível validar os arquivos salvos em outro momento com `python -m json.tool CAMINHO.json`. Identifique o material como saída sintética do ensaio. [Todas as demonstrações](../applications/README.md)
