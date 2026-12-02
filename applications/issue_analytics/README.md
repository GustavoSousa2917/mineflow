# Issue Analytics

Agrupa issues reais por estado, mês UTC de abertura e fechamento e labels. Calcula tempo decorrido em segundos apenas quando as duas datas estão disponíveis e coerentes. Contabiliza comentários reportados e permite coletar comentários de números selecionados, com contagem de autores conhecidos e estado de cada consulta.

```bash
python -m applications.issue_analytics --repository owner/repo --state all \
  --number 9 --output results/issues.json
python -m applications.issue_analytics --demo --output results/issues-demo.csv
```

`--start` e `--end` filtram por data de abertura. As distribuições de fechamento descrevem essa mesma coorte. Labels desconhecidas, datas e estados ausentes aparecem como dados indisponíveis. Threads incompletas e alvos fora da coorte ficam explícitos. O tempo decorrido inclui espera e não mede esforço de trabalho.
