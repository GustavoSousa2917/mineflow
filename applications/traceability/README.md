# Traceability Analyzer

Coleta PRs associados a um SHA e commits pertencentes a cada PR. Examina a discussão geral e comentários de revisão, distingue menções explícitas e recupera issues e comentários referenciados quando disponíveis no repositório consultado. A janela opcional usa a data de abertura de issues para registrar proximidade temporal.

```bash
python -m applications.traceability --repository owner/repo --git /caminho/repo \
  --sha SHA_COMPLETO --start 2025-01-01T00:00:00Z --end 2025-03-01T00:00:00Z \
  --output results/trace.json
python -m applications.traceability --demo --output results/trace-demo.csv
```

Confirme a identidade do repositório local antes de combinar as fontes. A aplicação preserva menções de outros repositórios, mas consulta somente as issues da origem configurada. Os tipos de evidência distinguem associação da API, referência textual e proximidade temporal. O manifesto descreve operações parciais e dados mutáveis. Uma referência documenta a menção e não estabelece causalidade.
