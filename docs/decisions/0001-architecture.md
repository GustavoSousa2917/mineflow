# ADR 0001 — Arquitetura modular orientada a contratos

## Estado

Aceita para orientar a evolução da biblioteca. A fundação entrega o empacotamento e a verificação inicial.

## Contexto

A MineFlow precisa atender aplicações distintas e começar com Git local. Serviços remotos, coletores personalizados e regras de pesquisa têm ritmos de mudança diferentes. O projeto também precisa limitar dependências e manter uma instalação simples em Linux e Codespaces.

## Decisão

- Adotar layout `src`, setuptools e Python 3.10 ou superior. Derivar os metadados da versão de `mineflow.__version__`.
- Usar `Miner` como fachada quando a coleta inicial estiver disponível. Definir contratos nas fronteiras entre operação de coleta, coletores, filtros e adaptadores, conforme surgirem casos concretos.
- Compor funções e objetos injetados. Introduzir estratégias de filtragem, iteração incremental e um registro de coletores conforme o roadmap exigir.
- Iniciar com Git local. Manter autenticação e protocolos remotos nos adaptadores e regras científicas na aplicação consumidora.
- Planejar manifestos e estado de conclusão junto à API de resultados para permitir interpretação e repetição das coletas.

## Alternativas consideradas

Acoplar a fachada ao GitHub simplificaria um fluxo remoto inicial, mas colocaria conceitos de um serviço específico no núcleo. Construir de início um sistema de plugins e hierarquias de classes aumentaria o número de contratos antes de haver implementações suficientes para validá-los.

## Consequências

O primeiro fluxo local servirá de base para validar os limites dos contratos antes da integração remota. Cada provedor deve traduzir suas capacidades e falhas, e os consumidores devem aplicar suas próprias regras de interpretação dos registros.
