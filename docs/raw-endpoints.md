# Endpoints GitHub autorizados

```python
from mineflow import Miner

miner = Miner.from_github("octocat/Hello-World", raw_routes=["contributors"])
result = miner.collect(
    "raw",
    parameters={"endpoint": "contributors", "query": {"per_page": 30}},
    fields=["login", "contributions"],
)
```

A lista `raw_routes` aprova caminhos exatos dentro do repositório configurado. Aceita `contributors` ou `/repos/octocat/Hello-World/contributors`; o caminho completo do próprio repositório também pode ser aprovado. A lista começa vazia e não aceita curingas. Cada solicitação usa GET e o mesmo cliente HTTPS, autenticação, retries, limites e validação de paginação dos coletores especializados.

O caminho contém apenas segmentos ASCII com letras, dígitos, ponto, hífen ou sublinhado. URLs completas, credenciais na URL, segmentos `.` e `..`, barras invertidas, escapes percentuais, fragments e parâmetros embutidos são rejeitados. Use `query` separadamente para até 12 chaves públicas com valores escalares `str`, `int` ou `bool`. Chaves que variem apenas por caixa, chaves de credenciais, URLs como valores e controles são rejeitados. `page` fica reservado ao coletor. `per_page` aceita inteiros de 1 a 100. Os parâmetros efetivos são registrados no manifesto. Use apenas valores públicos.

- Por padrão a resposta é um array de objetos. Um array vazio resulta em `EMPTY`.
- Com `items_path="dados.itens"`, o coletor percorre apenas chaves de objetos com essa grafia até chegar ao array. A seleção serve para envelopes paginados e não avalia código.
- Com `shape="object"`, o objeto inteiro forma um registro, inclusive `{}`. Nesse modo, paginação e `per_page` são incompatíveis.
- Respostas escalares, corpo vazio, JSON inválido ou itens de tipo incompatível falham. Registros válidos já aceitos permanecem disponíveis.
- A coleta genérica preserva campos, nulos, ordem e duplicatas da API. Filtros e projeção continuam disponíveis via `filters` e `fields`, independentemente de `query`.

O manifesto registra rota, parâmetros remotos, forma da resposta, páginas, limites e contagens. A coleta genérica possui dados potencialmente mutáveis e não fixa uma revisão. O suporte cobre os formatos descritos e links que mantêm o endpoint, identidade do repositório e parâmetros, mesmo quando o GitHub usa seu ID numérico. Endpoints que exigem outras metodologias de paginação, mídia ou formatos ficam fora desse contrato. [Paginação REST do GitHub](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api)
