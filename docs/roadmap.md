# Roadmap

| Versão | Entrega |
| --- | --- |
| 0.1.0 · fundação | Pacote instalável, versão verificável, ambiente de desenvolvimento, CI e documentação. |
| 0.1.0 · núcleo | Implementado com contratos, fachada `Miner`, registro por instância, seleção de campos, lotes e manifestos. |
| 0.1.0 · Git local | Implementada a coleta básica de commits a partir de uma revisão resolvida, com suporte a bare, worktree e shallow. |
| 0.1.0 · filtros | Implementados operadores genéricos, composição lógica, predicados personalizados e contagens no manifesto. |
| 0.1.0 · enriquecimento | Implementados patch e arquivos modificados sob demanda, com limites e proveniência. |
| 0.1.0 · conteúdo histórico | Implementada a recuperação dos lados anterior e posterior, com seleção, limites e estados por arquivo. |
| 0.1.0 · exportação | Implementados JSON, CSV e manifesto independente com publicação protegida. |
| 0.1.0 · MVP local | Consolidado com API, exemplos, documentação e distribuição local em wheel e sdist. |
| 0.2.0 · GitHub REST | Implementados cliente HTTPS, autenticação opcional, paginação, retries, coletores especializados e enriquecimento de commits. |
| 0.3.0 · mineração avançada | Implementados endpoints autorizados, composição, evidências documentais e temporais e histórico local por primeiros pais. |
| 0.4.0 · aplicações de reuso | Cinco aplicações descritivas e um pipeline científico independente com demonstrações offline. |
| v0.5 | Operação científica real após aprovação dos critérios e da revisão humana. |
| v1.0 | Consolidação da API, documentação e distribuição. |

## Backlog e histórias de usuário

| Versão | Prioridade | História | Critérios de aceitação |
| --- | --- | --- | --- |
| Fundação | P0 | Como desenvolvedor, quero instalar e verificar o pacote de um checkout limpo. | A instalação editável funciona com o extra `dev`. O teste confirma que a versão importada é 0.1.0 e coincide com os metadados. A CI está configurada para testar as três versões de Python. |
| Núcleo | P0 | Como integrador, quero conectar minhas extensões e distinguir falhas de coletas vazias. | As extensões sintéticas funcionam sem acesso externo. Cada solicitação gera um manifesto. Testes cobrem isolamento, ordem, projeção e preservação de resultados parciais. |
| Git local | P0 | Como usuário, quero coletar os commits alcançáveis a partir de uma referência. | Testes temporários verificam resolução, histórico fixado, metadados, seleção, merges e limites de repositórios shallow. |
| Filtros | P0 | Como usuário, quero selecionar candidatos de qualquer fonte e saber quantos registros foram descartados. | Operadores genéricos incluem prefixo e comparações temporais. A validação precede o acesso à fonte, e o manifesto distingue as três contagens. |
| Enriquecimento | P0 | Como usuário, quero obter diferenças para os commits selecionados. | Os campos aparecem quando solicitados. O manifesto registra a base usada e as indisponibilidades. |
| Conteúdo histórico | P0 | Como usuário, quero recuperar os blobs associados a uma alteração. | O conteúdo é associado ao lado, caminho e SHA, com estados explícitos para indisponibilidade e limites. |
| Exportação | P0 | Como consumidor, quero exportar dados que possa reproduzir. | As exportações JSON e CSV são legíveis por seus respectivos parsers. O manifesto inclui referência resolvida, filtros, campos solicitados, versão e estado da execução. |
| MVP local | P0 | Como integrador, quero instalar um artefato local em ambiente limpo. | Wheel e sdist oferecem a mesma API. O sdist contém as instruções, exemplos e fixtures necessárias à validação. |
| v0.2 | P1 | Como usuário do GitHub, quero coletar registros paginados com autenticação. | Testes com respostas simuladas cobrem múltiplas páginas, retry limitado e interrupção marcada como parcial. O conjunto de coletores cobre os tipos especificados em RF-06. |
| v0.3 | P2 | Como integrador, quero transformar registros e estender a coleta. | A coleta genérica valida endpoints autorizados. Testes cobrem composição de resultados, falhas parciais, proveniência, relações REST e histórico por primeiros pais. |
| v0.4 | P2 | Como analista, quero conectar commits, pull requests e issues e consultar revisões históricas. | Dados de teste cobrem referências resolvidas e ausentes. É possível recuperar conteúdo anterior e posterior em revisões identificáveis. |
| v0.5 | P3 | Como pesquisador, quero selecionar candidatos e reunir evidências em uma aplicação externa. | A aplicação registra evidências de padrões e motivações e documenta critérios de continuidade. A biblioteca pode ser instalada e usada sem essa aplicação. |
| v1.0 | P3 | Como consumidor, quero instalar e usar uma versão estável. | A distribuição pode ser instalada em ambiente limpo, e os exemplos da documentação funcionam com a API publicada. |
