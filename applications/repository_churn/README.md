# Repository Churn

Agrega mudanças por caminho e extensão e exporta evidências por SHA. Renomeações entram no caminho de destino e mantêm os dois caminhos nas evidências. Exclusões usam o caminho anterior. Somas incluem apenas linhas conhecidas. Os contadores de indisponibilidade são separados e totais inteiramente desconhecidos aparecem como nulos.

```bash
python -m applications.repository_churn --git /caminho/repo --ref main \
  --history-start REV_BASE --path src/demo.py --output results/churn.json
python -m applications.repository_churn --demo --output results/churn-demo.csv
```

Use `--start` e `--end` para limitar a agregação por data do commit. Use `--history-start` e `--path` para a consulta independente por primeiros pais. Renomeações seguem a detecção do Git. Churn descreve mudanças e serve para orientar investigação, sem inferir defeitos. O manifesto inclui as duas coletas quando o histórico é solicitado.
