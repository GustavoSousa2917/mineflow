# Requisitos

P0 cobre a fundação, o núcleo e a primeira entrega funcional, conforme o estado indicado. P1 amplia o suporte a fontes e operações essenciais. P2 cobre extensão e análise de histórico. P3 cobre aplicações consumidoras e consolidação.

## Requisitos funcionais

| ID | Prioridade | Estado | Requisito |
| --- | --- | --- | --- |
| RF-01 | P0 | Fundação | Instalar e importar `mineflow` e consultar a versão do pacote. |
| RF-02 | P0 | Implementado v0.1 | Coletar commits alcançáveis de uma revisão Git local via `Miner`, em ordem topológica, e sinalizar históricos shallow. |
| RF-03 | P0 | Implementado v0.1 | Enriquecer registros aceitos sob solicitação e registrar base, política, limites e falhas de diff e arquivos modificados. |
| RF-04 | P0 | Implementado v0.1 | Exportar registros em JSON e CSV, preservar estados e oferecer exportação independente do manifesto. |
| RF-05 | P1 | Implementado v0.2 | Coletar dados de GitHub com autenticação, paginação, retry limitado e indicação explícita de resultados parciais. |
| RF-06 | P1 | Implementado v0.2 | Disponibilizar coletores GitHub para commits, issues, pull requests, releases, tags, branches e comentários de discussão e revisão. |
| RF-07 | P2 | Implementado v0.3 | Coletar endpoints GET autorizados dentro do repositório GitHub configurado. |
| RF-08 | P2 | Possibilidade futura | Ampliar as transformações sobre registros. |
| RF-09 | P2 | Possibilidade futura | Permitir adaptadores adicionais, como GitLab e Bitbucket. |
| RF-10 | P2 | Implementado v0.3 | Associar registros, preservar origem das evidências e consultar histórico local por primeiros pais. |
| RF-11 | P3 | Implementado v0.4 | Demonstrar o uso da API por uma aplicação científica externa com dados sintéticos. |
| RF-12 | P0 | Implementado no núcleo | Injetar provedores e registrar coletores por instância, coletar um recurso ou um lote e gerar um manifesto por solicitação. |
| RF-13 | P0 | Implementado no núcleo | Projetar campos de primeiro nível e distinguir resultados completos, vazios, parciais e com falha. |
| RF-14 | P0 | Implementado v0.1 | Filtrar registros com operadores genéricos, incluindo prefixo do assunto, e registrar as contagens de examinados, aceitos e descartados. |
| RF-15 | P0 | Implementado v0.1 | Validar filtros declarativos compostos antes do acesso à fonte e aceitar predicados personalizados com limitação de reprodutibilidade explícita. |
| RF-16 | P0 | Implementado v0.1 | Recuperar texto anterior e posterior dos blobs associados às mudanças selecionadas, com identificação de estados, limites e proveniência. |
| RF-17 | P2 | Implementado v0.3 em coleta genérica | Consultar metadados do repositório e lista de contribuidores via rotas explicitamente autorizadas. |
| RF-18 | P2 | Implementado v0.3 | Comparar instantes por intervalo e aplicar observações longitudinais definidas pelo consumidor. |
| RF-19 | P3 | Implementado v0.4 | Demonstrar o reuso da MineFlow em cinco aplicações com CLI e exportação. |
| RF-20 | P3 | Consolidado em 1.0.0 | Distribuir wheel e sdist, com roteiro offline e evidências acadêmicas verificáveis. |

## Requisitos não funcionais

| ID | Prioridade | Requisito |
| --- | --- | --- |
| RNF-01 | P0 | Pacote instalável com setuptools, layout `src` e Python ≥ 3.10, com CI em 3.10, 3.12 e 3.14. |
| RNF-02 | P0 | Núcleo independente de detalhes dos provedores e de regras científicas. |
| RNF-03 | P0 | Credenciais operacionais fornecidas em tempo de execução e excluídas de logs e manifestos. Conteúdo minerado pode conter segredos históricos. |
| RNF-04 | P0 | Registrar parâmetros, versões e revisões suficientes para repetir a coleta quando a fonte permitir. |
| RNF-05 | P1 | Processar registros incrementalmente quando isso reduzir o uso de memória e explicitar falhas que interrompam a coleta. |
| RNF-06 | P1 | Preferir a biblioteca padrão e validar extensões por contratos documentados. |
| RNF-07 | P3 | Documentar instalação, API pública e exemplos para distribuição estável. |
| RNF-08 | P0 | O adaptador Git local deve usar o Git CLI em modo de leitura, com timeout e sem acesso remoto. |
| RNF-09 | P0 | Gerar wheel e sdist instaláveis em ambientes limpos e manter documentação, exemplos e fixtures no sdist. |

## Escopo da aplicação científica

A aplicação consumidora investigará quais eventos marcam a introdução de padrões GoF durante refatorações (RQ1), por quanto tempo as mudanças são válidas (RQ2) e quais motivos documentados explicam a introdução (RQ3). Ela utilizará commits candidatos com prefixo `refactor:`, diferenças, versões anterior e posterior do código, arquivos modificados, pull requests, referências a issues, issues abertas até dois meses antes da alteração e alterações posteriores.

O prefixo identifica candidatos. A confirmação de um padrão e a atribuição de motivação exigem evidências próprias. Uma alteração posterior em um arquivo exige análise da continuidade do padrão para classificar uma eventual remoção.
