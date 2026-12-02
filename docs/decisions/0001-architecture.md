# ADR 0001 — Arquitetura modular orientada a contratos

## Estado

Aceita. A fundação e o núcleo estão implementados na versão 0.1.0.

## Contexto

A MineFlow precisa atender aplicações distintas e começar com Git local. Serviços remotos, coletores personalizados e regras de pesquisa têm ritmos de mudança diferentes. O projeto também precisa limitar dependências e manter uma instalação simples em Linux e Codespaces.

## Decisão

- Adotar layout `src`, setuptools e Python 3.10 ou superior. Derivar os metadados da versão de `mineflow.__version__`.
- Usar `Miner` como fachada. Definir contratos estruturais com `Protocol` para coletores e provedores. Deixar capacidades específicas a cargo de cada integração.
- Injetar o provedor e os coletores. Usar um registro por instância, com nomes únicos, e consumir os registros por iteração. Adicionar estratégias de filtragem conforme o roadmap.
- Iniciar com Git local. Manter autenticação e protocolos remotos nos adaptadores e regras científicas na aplicação consumidora.
- Resolver a revisão uma vez por lote. Atribuir UUID próprio e estado explícito a cada manifesto. Usar `OperationalError` para representar falhas esperadas e preservar registros aceitos em resultados parciais. Propagar erros inesperados.

## Alternativas consideradas

Acoplar a fachada ao GitHub simplificaria um fluxo remoto inicial, mas colocaria conceitos de um serviço específico no núcleo. Construir de início um sistema de plugins e hierarquias de classes aumentaria o número de contratos antes de haver implementações suficientes para validá-los.

## Consequências

O núcleo pode ser exercitado com extensões sintéticas. O primeiro fluxo Git local servirá de base para validar os limites dos contratos antes da integração remota. Cada provedor deve traduzir suas capacidades e falhas, e os consumidores devem aplicar suas próprias regras de interpretação dos registros.
