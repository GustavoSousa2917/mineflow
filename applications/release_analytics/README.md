# Release Analytics

Lista releases e tags, agrupa por mês UTC de publicação e calcula intervalos entre as publicações disponíveis. Preserva os valores fornecidos de `draft` e `prerelease`. Associa pelo nome exato de `tag_name` e `name` no mesmo repositório. Tags também são listadas separadamente.

```bash
python -m applications.release_analytics --repository owner/repo --output results/releases.json
python -m applications.release_analytics --demo --output results/releases-demo.csv
```

O intervalo opcional `--start` e `--end` usa `published_at`; registros sem essa data ficam visíveis na listagem sem filtro. Intervalos de uma coleta parcial podem omitir publicações intermediárias. Uma tag pode existir sem release. A frequência descreve entregas observadas e não mede qualidade.
