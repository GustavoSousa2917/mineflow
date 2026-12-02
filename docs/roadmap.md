# Roadmap

| Versão | Entrega |
| --- | --- |
| 0.1.0 · fundação | Pacote instalável, versão verificável, ambiente de desenvolvimento, CI e documentação. |
| 0.1.0 · núcleo | Implementado com contratos, fachada `Miner`, registro por instância, seleção de campos, lotes e manifestos. |
| 0.1.0 · Git local | Implementada a coleta básica de commits a partir de uma revisão resolvida, com suporte a bare, worktree e shallow. |
| v0.1 · próximas entregas | Filtro por prefixo, diferenças e exportação JSON e CSV. |
| v0.2 | GitHub, autenticação, paginação, retry e coletores especializados. |
| v0.3 | Coleta de endpoints autorizados, composição de filtros, enriquecimento e transformação. |
| v0.4 | Relacionamentos entre registros e consulta ao histórico. |
| v0.5 | Exemplos de aplicações consumidoras e integração com a pesquisa externa. |
| v1.0 | Consolidação da API, documentação e distribuição. |

## Backlog e histórias de usuário

| Versão | Prioridade | História | Critérios de aceitação |
| --- | --- | --- | --- |
| Fundação | P0 | Como desenvolvedor, quero instalar e verificar o pacote de um checkout limpo. | A instalação editável funciona com o extra `dev`. O teste confirma que a versão importada é 0.1.0 e coincide com os metadados. A CI está configurada para testar as três versões de Python. |
| Núcleo | P0 | Como integrador, quero conectar minhas extensões e distinguir falhas de coletas vazias. | As extensões sintéticas funcionam sem acesso externo. Cada solicitação gera um manifesto. Testes cobrem isolamento, ordem, projeção e preservação de resultados parciais. |
| Git local | P0 | Como usuário, quero coletar os commits alcançáveis a partir de uma referência. | Testes temporários verificam resolução, histórico fixado, metadados, seleção, merges e limites de repositórios shallow. |
| v0.1 | P0 | Como usuário, quero selecionar mensagens por prefixo e obter diferenças. | Mensagens são filtradas pelo prefixo solicitado. Diferenças e arquivos modificados aparecem quando solicitados. |
| v0.1 | P0 | Como consumidor, quero exportar dados que possa reproduzir. | As exportações JSON e CSV são legíveis por seus respectivos parsers. O manifesto inclui referência resolvida, filtros, campos solicitados, versão e estado da execução. |
| v0.2 | P1 | Como usuário do GitHub, quero coletar registros paginados com autenticação. | Testes com respostas simuladas cobrem múltiplas páginas, retry limitado e interrupção marcada como parcial. O conjunto de coletores cobre os tipos especificados em RF-06. |
| v0.3 | P2 | Como integrador, quero transformar registros e estender a coleta. | A coleta genérica valida endpoints autorizados. Testes cobrem AND, OR, NOT e transformação dos registros selecionados. |
| v0.4 | P2 | Como analista, quero conectar commits, pull requests e issues e consultar revisões históricas. | Dados de teste cobrem referências resolvidas e ausentes. É possível recuperar conteúdo anterior e posterior em revisões identificáveis. |
| v0.5 | P3 | Como pesquisador, quero selecionar candidatos e reunir evidências em uma aplicação externa. | A aplicação registra evidências de padrões e motivações e documenta critérios de continuidade. A biblioteca pode ser instalada e usada sem essa aplicação. |
| v1.0 | P3 | Como consumidor, quero instalar e usar uma versão estável. | A distribuição pode ser instalada em ambiente limpo, e os exemplos da documentação funcionam com a API publicada. |
