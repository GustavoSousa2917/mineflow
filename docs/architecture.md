# Arquitetura

A MineFlow 1.0.0 organiza coleta, filtros, enriquecimento, resultados e publicação em módulos separados. Git local e GitHub REST atendem aos contratos de fonte. A exportação atua sobre resultados materializados.

## Responsabilidades

| Componente | Responsabilidade |
| --- | --- |
| `Miner` | Valida solicitações, resolve a revisão compartilhada do lote local ou a revisão de cada sessão remota e coordena os componentes registrados. |
| `Provider` | Identifica a fonte e resolve uma referência pública de revisão, quando disponível. |
| `RequestProvider` e `RequestSession` | Validam e isolam a configuração e a proveniência de cada solicitação remota. |
| `GitHubProvider` | Adapta endpoints REST conhecidos usando um cliente HTTPS injetável. |
| `ContextProvider` | Capacidade opcional para devolver a revisão e limitações observadas na resolução. |
| `LocalGitProvider` | Adapta o Git CLI para resolução de revisões e leitura de objetos de commit. |
| `CommitCollector` | Normaliza objetos de commit em registros MineFlow. |
| `Collector` | Obtém dados com uma capacidade apropriada do provedor e produz registros normalizados. |
| `Enricher` | Acrescenta campos explicitamente solicitados aos registros que passaram pelo filtro. |
| `CommitEnricher` | Produz patch, arquivos modificados e conteúdo histórico a partir de objetos Git fixados. |
| Motor de filtros | Valida expressões declarativas e avalia predicados sobre registros de qualquer coletor. |
| `CollectionRequest` e `CollectionContext` | Representam o recurso, os campos e o filtro selecionados pelo usuário, e o repositório e revisão entregues ao coletor. |
| `CollectionResult` e `ExecutionManifest` | Expõem os registros aceitos e os dados que descrevem a execução. |
| `Exporter` | Serializa resultados a um fluxo de texto, com JSON e CSV como estratégias intercambiáveis. |
| Aplicação consumidora | Escolhe e injeta extensões e interpreta os registros de acordo com seu domínio. |

```mermaid
flowchart LR
    Consumer[Aplicação consumidora] --> Miner["Fachada · Miner"]
    Miner --> Registry["Registro por instância"]
    Miner --> Contracts["Contratos · Provider, Collector e Enricher"]
    LocalGit[LocalGitProvider] -. satisfaz .-> Contracts
    Commits[CommitCollector] -. satisfaz .-> Contracts
    Commits -->|capacidade de ler objetos| LocalGit
    Enrich[CommitEnricher] -. satisfaz .-> Contracts
    Enrich -->|comparação e leitura limitada de blobs| LocalGit
    LocalGit --> CLI[Git CLI]
    GitHub[GitHubProvider] -. satisfaz .-> Contracts
    GitHub --> HTTPS[Cliente HTTPS GET]
    Miner --> Filters[Motor de filtros]
    Miner --> Result[Resultado e manifesto]
    Result --> Export[Publicação de arquivos]
    Export --> Strategy[Exporter: JSON ou CSV]
```

## Contratos e execução

- `Provider` e `Collector` são protocolos estruturais de `typing.Protocol`. Implementações podem satisfazê-los sem herança. A fachada verifica os atributos essenciais em tempo de execução. O contrato do provedor expõe `name` e `resolve(repository)`. Operações de leitura específicas são definidas pela integração. O coletor pode verificar a capacidade de que precisa e deve usar a revisão do contexto quando a fonte permitir leitura por revisão.
- `Collector.collect(context, provider)` retorna um iterável de mapeamentos com chaves de texto. O coletor sinaliza interrupções operacionais esperadas com `OperationalError`. A fachada consome os registros um a um. A versão atual materializa todos os resultados em memória para permitir consultas repetidas, o que limita o volume que cabe em uma chamada. O contrato iterável mantém aberta a possibilidade de uma API de streaming futura. Cada registro aceito tem uma cópia superficial de somente leitura. Valores internos conservam suas referências originais.
- `Miner.collect(request)` aceita o nome exato do recurso ou uma `CollectionRequest`. `collect_many(requests)` valida o lote inteiro antes de acessar a fonte e devolve uma tupla na ordem recebida, com entradas repetidas preservadas. Um lote vazio devolve uma tupla vazia sem consultar a fonte. Colisões no registro geram `ConfigurationError`. Solicitações inválidas geram `InvalidRequestError`, com `UnknownResourceError` para recursos sem coletor. Todas derivam de `MineFlowError`.
- `CollectionRequest.filters` aceita uma expressão declarativa validada e copiada ou um predicado Python. A filtragem ocorre antes da projeção, e o manifesto distingue registros examinados, aceitos e descartados. Consulte a [semântica dos filtros](filters.md).
- Provedores com `RequestProvider` validam sessões por solicitação antes de acessar a fonte. Cada sessão pode registrar `source_metadata` e resolver a revisão separadamente. A resolução compartilhada dos provedores existentes permanece disponível. [Integração GitHub](github.md)
- `CollectionRequest.include` escolhe enriquecimentos registrados por recurso. O núcleo enriquece apenas registros aceitos, antes de projetar campos. O manifesto guarda tentativas e limites, sem incluir os payloads. [Políticas de enriquecimento](enrichment.md)
- `CollectionRequest.fields` seleciona chaves de primeiro nível. `None` preserva todos os campos. A seleção explícita preserva a ordem da primeira ocorrência de cada campo, omite campos ausentes e mantém valores presentes iguais a `None`. Uma lista vazia produz um mapeamento vazio por registro coletado, sem alterar a contagem.
- Cada manifesto tem um `execution_id` UUID v4 distinto, inclusive em lotes com recursos repetidos. Registra a fonte, o repositório, a revisão repassada ao coletor, a versão da biblioteca, a solicitação normalizada, os horários UTC, a quantidade e o estado. O horário inicial é compartilhado pelo lote e inclui a resolução. O término é registrado por solicitação.
- Um provedor que também satisfaz `ContextProvider` pode devolver `CollectionContext` com códigos públicos de limitação. O núcleo preserva o identificador público de repositório e inclui esses códigos no manifesto. Provedores existentes continuam usando `resolve(repository)`.
- O manifesto reflete a revisão informada pelo provedor. Para garantir a leitura da revisão registrada, o coletor deve respeitar o contexto. Quando o provedor devolve `None` com sucesso, o manifesto inclui `revision_unavailable` em `limitations`. Quando a resolução falha, `failure.stage` registra `resolve` e a revisão fica ausente.
- O manifesto registra o recurso, campos, filtros, enriquecimentos e parâmetros públicos. A coleta genérica admite um mapa `query` com valores escalares, que é copiado e congelado. O núcleo usa apenas o nome e a revisão pública fornecidos pelo provedor. URLs com credenciais na autoridade, query ou fragmento são rejeitadas nos identificadores registrados, sem reproduzir o valor no erro. Tokens em caminhos ou identificadores opacos exigem cuidado do consumidor e das extensões. A configuração de autenticação deve permanecer no provedor.

| Estado | Condição |
| --- | --- |
| `COMPLETE` | A coleta terminou com registros e todos os enriquecimentos solicitados foram concluídos. |
| `EMPTY` | A coleta terminou com sucesso e nenhum registro foi aceito. |
| `PARTIAL` | Uma falha operacional interrompeu a coleta após registros aceitos ou deixou algum enriquecimento indisponível. |
| `FAILED` | A resolução da revisão falhou ou o coletor foi interrompido antes de aceitar registros. |

Configuração inválida gera `ConfigurationError`. Solicitações inválidas geram `InvalidRequestError` antes do acesso à fonte. Provedores e coletores devem traduzir falhas operacionais esperadas em `OperationalError`. A fachada registra somente a etapa e a classe dessa exceção, sem mensagem ou causa. Uma falha operacional de resolução afeta todo o lote quando a revisão é compartilhada e apenas a solicitação quando a fonte usa sessões. Uma falha operacional de coleta afeta sua solicitação, preserva os registros aceitos e permite continuar com as demais. Exceções fora de `OperationalError`, violações de contrato e interrupções de processo propagam e encerram a chamada, sem retornar o lote.

## Git local e coleta de commits

`LocalGitProvider(path, *, ref="HEAD", timeout=30.0)` aceita caminhos absolutos e relativos à criação do objeto. Informe a raiz de um repositório comum, bare ou worktree. Forneça separadamente a `Miner` um identificador público para o manifesto. O adaptador usa o Git CLI no `PATH`. A matriz de verificação desta entrega inclui Git 2.43.0 e 2.56.0. Cada comando tem seu próprio timeout em segundos. O exemplo executável é `python examples/local_commits.py CAMINHO --ref HEAD`.

HEAD, branches, tags e hashes (inclusive abreviaturas não ambíguas) são resolvidos para um identificador completo de commit, independentemente do tamanho do hash. Referências inexistentes, que começam por hífen ou apontam para objetos que não são commits geram `FAILED` na resolução. Para `HEAD` simbólico não nascido em um repositório sem refs, a coleta devolve `EMPTY`, revisão ausente e `revision_unavailable`. Uma referência explícita inexistente continua sendo falha mesmo em um repositório vazio. Se HEAD aponta para uma referência presente, mas inválida, a resolução sinaliza falha de repositório.

O coletor parte do SHA repassado pelo núcleo e percorre somente os commits alcançáveis, sem reler HEAD e sem incluir automaticamente outras branches. A ordem é a de `git rev-list --topo-order`, com descendentes antes de seus ancestrais. As datas individuais são preservadas, e a ordem não é cronológica. Em repositórios shallow, o manifesto registra `shallow_history`. Somente o trecho local alcançável é percorrido, e os IDs dos pais declarados são preservados mesmo quando seus objetos não estão disponíveis. Assim, um commit de fronteira não é confundido com um commit raiz.

O Git devolve os objetos em quadros com tamanho explícito. O coletor decodifica identidades e mensagem usando a codificação declarada pelo commit ou UTF-8 quando ausente. Dados que não podem ser lidos ou decodificados geram falha operacional. Um erro após registros aceitos preserva esses registros e a revisão no resultado `PARTIAL`. Em clones parciais, objetos ausentes geram falha operacional sem busca remota. A saída binária do Git e os registros são materializados em memória.

| Campos | Tipo e representação |
| --- | --- |
| `sha` | `str` com o identificador completo do commit. |
| `message` | `str` com a mensagem, incluindo quebras de linha e espaços finais armazenados. |
| `subject` | `str` com o primeiro parágrafo da mensagem resumido em uma linha. |
| `author_name`, `author_email` | `str` com a identidade gravada do autor. |
| `committer_name`, `committer_email` | `str` com a identidade gravada de quem registrou o commit. |
| `authored_at`, `committed_at` | `str` ISO 8601 com segundos e o deslocamento gravado pelo Git, inclusive a representação `-00:00` para `-0000`. |
| `parents` | `tuple[str, ...]` em ordem declarada. A tupla vazia identifica um commit raiz. |
| `is_merge` | `bool` verdadeiro quando o objeto declara mais de um pai. |

Os testes de integração usam repositórios temporários e são marcados como skip quando o Git CLI não está disponível. Os testes do núcleo continuam independentes do Git.

```mermaid
classDiagram
    class Miner {
        +register_collector(resource, collector)
        +register_enricher(resource, names, enricher)
        +collect(request) CollectionResult
        +collect_many(requests) tuple
    }
    class Provider {
        <<interface>>
        +name
        +resolve(repository)
    }
    class Collector {
        <<interface>>
        +collect(context, provider) Iterable
    }
    class CollectionRequest {
        +resource
        +fields
        +filters
        +include
    }
    class Enricher {
        <<interface>>
        +enrich(context, provider, record, include)
    }
    class CommitEnricher
    class ContextProvider {
        <<interface>>
        +resolve_context(repository)
    }
    class LocalGitProvider {
        +iter_commit_objects(revision)
        +commit_comparison(oid, base)
    }
    class CommitCollector
    class CollectionContext {
        +repository
        +revision
        +limitations
    }
    class CollectionResult {
        +records
        +status
        +manifest
    }
    class ExecutionManifest {
        +execution_id
        +revision
        +failure
        +limitations
        +examined_count
        +accepted_count
        +discarded_count
        +enrichment_attempts
        +enriched_count
    }
    Provider <|-- ContextProvider
    ContextProvider <|.. LocalGitProvider
    Collector <|.. CommitCollector
    Miner --> Provider
    Miner --> Collector : registro
    Miner --> Enricher : registro
    Enricher <|.. CommitEnricher
    CommitEnricher ..> LocalGitProvider
    Miner ..> CollectionRequest
    Miner ..> CollectionResult
    Collector ..> CollectionContext
    Collector ..> Provider
    CollectionResult *-- ExecutionManifest
    ExecutionManifest --> CollectionRequest
```

```mermaid
sequenceDiagram
    actor Consumer as Consumidor
    participant Miner
    participant Provider as LocalGitProvider
    participant Collector as CommitCollector
    participant Enricher as CommitEnricher
    participant Git as Git CLI
    Consumer->>Miner: collect(commits)
    Miner->>Provider: resolve_context(identificador público)
    Provider->>Git: rev-parse e detecção de shallow
    alt revisão resolvida
        Provider-->>Miner: contexto com SHA fixado
        Miner->>Collector: collect(contexto, provedor)
        Collector->>Provider: iter_commit_objects(SHA)
        Provider->>Git: rev-list e cat-file em lote
        Git-->>Provider: objetos com tamanho explícito
        Provider-->>Collector: objetos de commit
        Collector-->>Miner: registros normalizados
        Miner->>Miner: filtrar registros básicos
        opt registro aceito com enriquecimento solicitado
            Miner->>Enricher: enriquecer registro
            Enricher->>Provider: preparar e ler a comparação fixada
            Provider->>Git: diff-tree em área isolada
            opt conteúdo histórico solicitado
                Enricher->>Provider: ler IDs do lado solicitado
                Provider->>Git: cat-file verifica tipo, tamanho e lê blob
            end
            Enricher-->>Miner: valores completos ou parciais e proveniência
        end
        Miner->>Miner: projetar campos
        Miner->>Miner: montar manifesto com as contagens
    else HEAD não nascido
        Provider-->>Miner: contexto sem revisão
        Miner->>Collector: collect(contexto, provedor)
        Collector-->>Miner: nenhum registro
    else falha operacional de resolução
        Provider-->>Miner: OperationalError
    end
    Miner-->>Consumer: resultado e manifesto
```

A recuperação de conteúdo reutiliza os IDs da comparação e mantém as falhas individuais no valor e na proveniência. [Conteúdo histórico](source-snapshots.md)

A exportação recebe o resultado materializado. O publicador prepara arquivos temporários, delega a serialização ao `Exporter` selecionado e publica os destinos. [Esquema e falhas de publicação](exporting.md)

```mermaid
sequenceDiagram
    actor Consumer as Consumidor
    participant Result as CollectionResult
    participant Publish as Publicador
    participant Exporter
    Consumer->>Result: export(destino, opções)
    Result->>Publish: preparar saídas
    Publish->>Exporter: write(resultado, fluxo)
    Exporter-->>Publish: documento escrito
    opt manifesto auxiliar solicitado
        Publish->>Publish: preparar JSON do manifesto
    end
    Publish->>Publish: publicar principal e depois o auxiliar
    Publish-->>Consumer: caminhos efetivamente publicados
```

```mermaid
sequenceDiagram
    participant Miner
    participant Session as Sessão GitHub
    participant Client as Cliente HTTPS
    participant API as GitHub REST
    participant Provider as GitHubProvider
    participant Collector as GitHubCollector
    Miner->>Provider: for_request(repositório, solicitação) sem I/O
    Provider-->>Miner: sessão vinculada
    opt histórico de commits
        Miner->>Session: resolve_context(repositório)
        Session->>Client: buscar SHA inicial
        Client->>API: GET
    end
    Miner->>Collector: collect(contexto, sessão)
    loop páginas autorizadas
        Collector->>Session: ler páginas
        Session->>Client: GET com orçamento
        Client->>API: GET com TLS
        API-->>Client: JSON e link de continuação
        Client-->>Session: resposta validada
        Session-->>Collector: registros da fonte
        Collector-->>Miner: registros normalizados ou originais para raw
    end
    Miner->>Session: source_metadata()
    Session-->>Miner: metadados da fonte
```

## Padrões e mecanismos

| Padrão GoF | Classes e operações | Efeito no reuso |
| --- | --- | --- |
| Facade | `Miner.collect` e `Miner.collect_many` | As aplicações trabalham com o mesmo fluxo de validação, coleta, filtragem, enriquecimento e proveniência. |
| Adapter | `LocalGitProvider.resolve_context` e `iter_commit_objects`; `GitHubProvider.for_request` e a sessão vinculada | Git CLI e GitHub REST são acessados com os mesmos contratos de coleta. Cada integração preserva suas políticas de revisão. |
| Strategy | `CollectionResult.export`, `JSONExporter.write`, `CSVExporter.write` e `Exporter.write` | A serialização é substituível sem mudar a coleta ou a política de publicação. |

Portas e adaptadores são uma organização arquitetural. Registro por instância, composição, injeção de dependências e configuração são mecanismos de montagem e variabilidade. `Miner.from_git` e `Miner.from_github` são métodos de conveniência para montagem dos componentes. `Protocol` e iteração sobre `Iterable` são mecanismos de Python.

## Mineração avançada

```mermaid
flowchart TD
    App --> Miner
    Miner --> GitHubProvider
    Miner --> LocalGitProvider
    GitHubProvider --> HTTPClient
    LocalGitProvider --> GitCLI[Git CLI]
    Miner --> Result[CollectionResult]
    Result --> Composition[Funções de composição e evidências]
    LocalGitProvider --> History[Histórico por primeiros pais]
    History --> Miner
    History --> Observer[Observador do consumidor]
    Composition --> Export[JSON ou CSV]
```

`Miner.from_git` e `Miner.from_github` compõem as implementações oficiais por instância. Os contratos e a execução da fachada continuam genéricos. Composição e observações trabalham sobre resultados e conservam seus manifestos. O histórico fixa os dois extremos e reutiliza a coleta de commits e os enriquecimentos. Consulte o [ADR de mineração avançada](decisions/0007-advanced-mining.md).

## Aplicações consumidoras

As aplicações consumidoras ficam em `applications/`, fora de `src/mineflow`. A configuração e as regras de métricas, análise estática e revisão humana permanecem nas aplicações. A biblioteca mantém seus contratos independentes. Consulte a [matriz de reuso](reuse-demonstration.md).


| Módulos | Dependências relevantes |
| --- | --- |
| `miner.py`, `contracts.py`, `models.py`, `filters.py`, `enrichment.py` | Fluxo genérico, protocolos e dados. Os atalhos em `Miner` montam os componentes oficiais sob demanda. |
| `providers/`, `collectors/`, `enrichers/`, `http/` | Tradução do Git CLI e de GitHub REST, além de operações concretas de leitura. |
| `evidence.py`, `history.py` | Composição sobre resultados e consulta de histórico com o adaptador Git local. |
| `exporters/` | Serialização e publicação de resultados. |
| `applications/` | Consumidores da API pública. A biblioteca pode ser instalada e usada de forma independente. |
