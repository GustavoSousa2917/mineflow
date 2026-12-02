# ADR 0007 · Consultas avançadas e proveniência composta

Estado: aceito para a versão 0.3.0.

O adaptador GitHub permite rotas GET exatas por instância e por repositório, com forma de resposta declarada. A reaplicação da política de transporte em links de paginação mantém host, parâmetros e identidade do repositório. Isso permite coletar recursos sem adicionar caminhos arbitrários à API ou ao núcleo.

A composição opera sobre resultados materializados. Associações por campo e agrupamentos guardam os manifestos originais, os critérios e as limitações. Uma associação Git local–GitHub exige o mesmo SHA completo e uma identidade de repositório explicitada pelo consumidor. Proveniência de origem distingue evidência confirmada pela API, referência textual e proximidade temporal.

O histórico local segue primeiros pais e reutiliza o coletor e os enriquecedores de commits. Os SHAs delimitam a janela independentemente da ordem cronológica. O histórico longitudinal aplica critérios definidos pelo consumidor, incluindo indisponibilidade e censura à direita, sem interpretação de domínio na biblioteca.

A fachada `Miner` oferece atalhos que montam a mesma composição explícita. Os métodos de conveniência são pontos de construção e não dependem de uma hierarquia de criadores. Permanecem Facade na API pública, Adapter nas integrações e Strategy nos exportadores intercambiáveis.
