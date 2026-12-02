# ADR 0004 — Recuperação de conteúdo por IDs de objetos

## Estado

Aceita e implementada na Etapa 6.

## Decisão

Ampliar `CommitEnricher` com dois campos independentes. Reutilizar a base e a área administrativa temporária da comparação. A saída raw do Git fornece os IDs, modos e caminhos para cada lado. Se disponível, a mesma listagem que gerou `changed_files` alimenta a recuperação. Sem estatísticas solicitadas, somente raw é necessário.

Consultar tipo e tamanho antes da leitura limitada de cada blob. Manter cache apenas por commit e distinguir inexistência esperada, falhas operacionais e conteúdo fora da política textual. O núcleo registra valores incompletos com proveniência imutável e preserva o conteúdo válido e as contagens anteriores.

## Alternativas consideradas

Resolver cada caminho a partir de uma revisão repetiria informações da comparação. Fazer checkout introduziria estado mutável, risco de conversões e dependência do diretório de trabalho. Reconstruir arquivos a partir de patches dependeria de contexto e não forneceria uma leitura integral confiável.

## Consequências

A leitura de blob usa uma consulta conjunta de tipo e tamanho e outro subprocesso para o conteúdo, com reaproveitamento por ID. O isolamento do Git continua no Adapter `LocalGitProvider`, enquanto a Facade `Miner` coordena o enriquecimento sem conhecer conceitos Git.
