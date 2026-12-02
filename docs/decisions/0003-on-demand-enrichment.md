# ADR 0003 — Enriquecimento explícito após filtragem

## Estado

Aceita e implementada na Etapa 5.

## Decisão

O consumidor declara `include` e registra enriquecedores por recurso. O núcleo valida o lote inteiro, filtra registros básicos, executa apenas os enriquecimentos pedidos e então projeta os campos. Uma operação pode produzir vários resultados independentes e compartilhar a preparação. O contrato estrutural preserva a independência do núcleo e evita dependências entre enriquecedores.

Para Git local, o adaptador prepara uma comparação por commit em um diretório Git temporário sem índice, apontado para o banco de objetos existente. Esse isolamento evita leituras oportunistas do diretório de trabalho e influências de configuração local durante a comparação. O patch e a combinação NUL de `--raw` com `--numstat` têm saídas separadas, permitindo limites independentes e preservação de um resultado quando o outro falha. Os arquivos e o manifesto são derivados do mesmo par de SHAs.

O núcleo mantém registros básicos e campos enriquecidos válidos após falhas operacionais. Indisponibilidades são registradas sem os payloads. Erros inesperados propagam.

## Alternativas consideradas

Enriquecer todos os commits antes de filtrar demandaria trabalho desnecessário. Deduzir a operação a partir da projeção tornaria seu custo implícito. Derivar a lista de arquivos do patch prejudicaria a interpretação de caminhos e binários, e acoplaria a disponibilidade dos dois resultados.

## Consequências

Há dois subprocessos de comparação quando ambos os campos são solicitados. Cada um precisa calcular o diff e pode executar detecção de renomeações. A preparação, a base e a política são compartilhadas. Os limites restringem a saída capturada por comando, e o núcleo ainda materializa os resultados do lote.

- [Formato de diferenças no Git](https://git-scm.com/docs/git-diff-tree)
