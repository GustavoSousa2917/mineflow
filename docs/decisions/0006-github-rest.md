# ADR 0006 — GitHub REST por sessões de coleta

## Estado

Aceita e implementada na versão 0.2.0.

## Decisão

`GitHubProvider` atua como Adapter. Usa um cliente HTTPS GET independente com transporte, relógio e espera injetáveis. A origem é fixa, e redirecionamentos são recusados. Cada página valida rota, parâmetros, sequência e, quando necessário, a identidade numérica do repositório.

O núcleo conserva o contrato `Provider` e aceita a capacidade opcional `RequestProvider`. Ela valida e prepara todas as sessões sem I/O antes da coleta. Cada sessão fixa uma revisão apenas para commits e registra a proveniência efetiva. O núcleo continua coordenando filtros, estados, projeção, enriquecimento e exportação.

Os coletores normalizam apenas os recursos aprovados. Não é oferecida coleta de endpoints arbitrários. O enriquecedor usa JSON com arquivos e fragmentos por caminho. A completude de patches não é presumida.

## Consequências

O cliente usa conexões HTTPS verificadas, sem dependências Python obrigatórias. O isolamento de sessões permite falhas independentes em lotes. A comparação completa e o conteúdo histórico continuam a cargo do Git local. Facade permanece em `Miner`, Adapter é aplicado aos provedores Git e GitHub e Strategy permanece nos exportadores.
