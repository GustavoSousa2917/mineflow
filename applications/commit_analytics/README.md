# Commit Analytics

Descreve a atividade de um histórico Git fixado. Agrupa por mês UTC da data de registro do commit, nome de autor e prefixo de assunto. Prefixos convencionais com escopo ou marcador de quebra aparecem nas distribuições. A lista estrita de candidaturas usa `refactor:` literal. O CLI e a função `run(miner, start=..., end=...)` reutilizam coleta, filtro temporal, projeção e exportação.

```bash
python -m applications.commit_analytics --git /caminho/repo --ref main \
  --start 2025-01-01T00:00:00Z --end 2025-03-01T00:00:00Z \
  --output results/commits.json
python -m applications.commit_analytics --demo --output results/commits-demo.csv
```

O intervalo é opcional, com início inclusivo e fim exclusivo. Homônimos podem ser agrupados. Uma pessoa pode usar vários nomes. Prefixos ausentes ou fora da gramática ficam no grupo nulo. A contagem descreve commits disponíveis, sem medir produtividade individual. O manifesto guarda o estado da coleta de origem.
