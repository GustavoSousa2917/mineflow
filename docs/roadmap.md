# Roadmap

| Versão | Entrega planejada |
| --- | --- |
| 0.1.0 · fundação | Pacote instalável, versão verificável, ambiente de desenvolvimento, CI e documentação. |
| v0.1 · núcleo | Fachada `Miner`, Git local, commits, filtro por prefixo, diferenças, JSON, CSV e manifestos. |
| v0.2 | GitHub, autenticação, paginação, retry e coletores especializados. |
| v0.3 | Coleta de endpoints autorizados, composição de filtros, seleção de campos, enriquecimento, transformação e extensão por terceiros. |
| v0.4 | Relacionamentos entre registros e consulta ao histórico. |
| v0.5 | Exemplos de aplicações consumidoras e integração com a pesquisa externa. |
| v1.0 | Consolidação da API, documentação e distribuição. |

## Backlog e histórias de usuário

| Versão | Prioridade | História | Critérios de aceitação |
| --- | --- | --- | --- |
| Fundação | P0 | Como desenvolvedor, quero instalar e verificar o pacote de um checkout limpo. | A instalação editável funciona com o extra `dev`. O teste confirma que a versão importada é 0.1.0 e coincide com os metadados. A CI está configurada para testar as três versões de Python. |
| v0.1 | P0 | Como usuário de Git local, quero coletar commits de um escopo e selecionar mensagens por prefixo. | Um repositório de teste com mensagens variadas produz os commits esperados. Diferenças e arquivos modificados aparecem quando solicitados. |
| v0.1 | P0 | Como consumidor, quero exportar dados que possa reproduzir. | As exportações JSON e CSV são legíveis por seus respectivos parsers. O manifesto inclui referência resolvida, filtros, campos solicitados, versão e estado da execução. |
| v0.2 | P1 | Como usuário do GitHub, quero coletar registros paginados com autenticação. | Testes com respostas simuladas cobrem múltiplas páginas, retry limitado e interrupção marcada como parcial. O conjunto de coletores cobre os tipos especificados em RF-06. |
| v0.3 | P2 | Como integrador, quero transformar registros e estender a coleta. | Um coletor externo funciona sem editar o núcleo. A coleta genérica valida endpoints autorizados. Testes cobrem AND, OR, NOT e projeção de campos. |
| v0.4 | P2 | Como analista, quero conectar commits, pull requests e issues e consultar revisões históricas. | Dados de teste cobrem referências resolvidas e ausentes. É possível recuperar conteúdo anterior e posterior em revisões identificáveis. |
| v0.5 | P3 | Como pesquisador, quero selecionar candidatos e reunir evidências em uma aplicação externa. | A aplicação registra evidências de padrões e motivações e documenta critérios de continuidade. A biblioteca pode ser instalada e usada sem essa aplicação. |
| v1.0 | P3 | Como consumidor, quero instalar e usar uma versão estável. | A distribuição pode ser instalada em ambiente limpo, e os exemplos da documentação funcionam com a API publicada. |
