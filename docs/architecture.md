# Arquitetura

A versão 0.1.0 implementa a fachada e o núcleo de coleta. Fontes reais, filtros, enriquecimento e exportação fazem parte do [roadmap](roadmap.md).

## Responsabilidades

| Componente | Responsabilidade |
| --- | --- |
| `Miner` | Valida solicitações, resolve uma revisão por chamada e coordena os coletores registrados na instância. |
| `Provider` | Identifica a fonte e resolve uma referência pública de revisão, quando disponível. |
| `Collector` | Obtém dados com uma capacidade apropriada do provedor e produz registros normalizados. |
| `CollectionRequest` e `CollectionContext` | Representam o recurso e os campos selecionados pelo usuário, e o repositório e revisão entregues ao coletor. |
| `CollectionResult` e `ExecutionManifest` | Expõem os registros aceitos e os dados que descrevem a execução. |
| Aplicação consumidora | Escolhe e injeta extensões e interpreta os registros de acordo com seu domínio. |

```mermaid
flowchart LR
    Consumer[Aplicação consumidora] --> Miner["Fachada · Miner"]
    Miner --> Registry["Registro por instância"]
    Miner --> Contracts["Contratos · Provider e Collector"]
    Provider[Implementação de provedor] -. satisfaz .-> Contracts
    Collector[Implementação de coletor] -. satisfaz .-> Contracts
    Collector --> Provider
    Miner --> Result[Resultado e manifesto]
```

## Contratos e execução

- `Provider` e `Collector` são protocolos estruturais de `typing.Protocol`. Implementações podem satisfazê-los sem herança. A fachada verifica os atributos essenciais em tempo de execução. O contrato do provedor expõe `name` e `resolve(repository)`. Operações de leitura específicas são definidas pela integração. O coletor pode verificar a capacidade de que precisa e deve usar a revisão do contexto quando a fonte permitir leitura por revisão.
- `Collector.collect(context, provider)` retorna um iterável de mapeamentos com chaves de texto. O coletor sinaliza interrupções operacionais esperadas com `OperationalError`. A fachada consome os registros um a um. A versão atual materializa todos os resultados em memória para permitir consultas repetidas, o que limita o volume que cabe em uma chamada. O contrato iterável mantém aberta a possibilidade de uma API de streaming futura. Cada registro aceito tem uma cópia superficial de somente leitura. Valores internos conservam suas referências originais.
- `Miner.collect(request)` aceita o nome exato do recurso ou uma `CollectionRequest`. `collect_many(requests)` valida o lote inteiro antes de acessar a fonte e devolve uma tupla na ordem recebida, com entradas repetidas preservadas. Um lote vazio devolve uma tupla vazia sem consultar a fonte. Colisões no registro geram `ConfigurationError`. Solicitações inválidas geram `InvalidRequestError`, com `UnknownResourceError` para recursos sem coletor. Todas derivam de `MineFlowError`.
- `CollectionRequest.fields` seleciona chaves de primeiro nível. `None` preserva todos os campos. A seleção explícita preserva a ordem da primeira ocorrência de cada campo, omite campos ausentes e mantém valores presentes iguais a `None`. Uma lista vazia produz um mapeamento vazio por registro coletado, sem alterar a contagem.
- Cada manifesto tem um `execution_id` UUID v4 distinto, inclusive em lotes com recursos repetidos. Registra a fonte, o repositório, a revisão repassada ao coletor, a versão da biblioteca, a solicitação normalizada, os horários UTC, a quantidade e o estado. O horário inicial é compartilhado pelo lote e inclui a resolução. O término é registrado por solicitação.
- O manifesto reflete a revisão informada pelo provedor. Para garantir a leitura da revisão registrada, o coletor deve respeitar o contexto. Quando o provedor devolve `None` com sucesso, o manifesto inclui `revision_unavailable` em `limitations`. Quando a resolução falha, `failure.stage` registra `resolve` e a revisão fica ausente.
- Os parâmetros efetivos são o recurso e a seleção de campos copiada para uma tupla. Valores aninhados são rejeitados. O núcleo usa apenas o nome e a revisão pública fornecidos pelo provedor. URLs com credenciais na autoridade, query ou fragmento são rejeitadas nos identificadores registrados, sem reproduzir o valor no erro. Tokens em caminhos ou identificadores opacos exigem cuidado do consumidor e das extensões. A configuração de autenticação deve permanecer no provedor.

| Estado | Condição |
| --- | --- |
| `COMPLETE` | A coleta terminou e aceitou pelo menos um registro. |
| `EMPTY` | A coleta terminou com sucesso e nenhum registro foi aceito. |
| `PARTIAL` | A coleta foi interrompida após aceitar ao menos um registro. |
| `FAILED` | A resolução da revisão falhou ou o coletor foi interrompido antes de aceitar registros. |

Configuração inválida gera `ConfigurationError`. Solicitações inválidas geram `InvalidRequestError` antes do acesso à fonte. Provedores e coletores devem traduzir falhas operacionais esperadas em `OperationalError`. A fachada registra somente a etapa e a classe dessa exceção, sem mensagem ou causa. Uma falha operacional de resolução afeta todo o lote. Uma falha operacional de coleta afeta sua solicitação, preserva os registros aceitos e permite continuar com as demais. Exceções fora de `OperationalError`, violações de contrato e interrupções de processo propagam e encerram a chamada, sem retornar o lote.

```mermaid
classDiagram
    class Miner {
        +register_collector(resource, collector)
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
    }
    class CollectionContext {
        +repository
        +revision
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
    }
    Miner --> Provider
    Miner --> Collector : registro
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
    participant Provider as Provedor injetado
    participant Collector as Coletor registrado
    Consumer->>Miner: collect_many(solicitações)
    Miner->>Miner: validar lote e localizar coletores
    Miner->>Provider: resolve(repositório)
    alt revisão resolvida ou indisponível
        Provider-->>Miner: revisão ou None
        loop solicitações em ordem
            Miner->>Collector: collect(contexto, provedor)
            Collector->>Provider: acessar capacidade da fonte
            loop registros até o fim ou interrupção
                Collector-->>Miner: registro normalizado
                Miner->>Miner: projetar e guardar registro
            end
            Miner->>Miner: montar resultado e manifesto
        end
    else falha operacional na resolução
        Provider-->>Miner: OperationalError
        Miner->>Miner: produzir um resultado failed por solicitação
    end
    Miner-->>Consumer: tupla de resultados
    Note over Consumer,Miner: Erros inesperados propagam e encerram a chamada
```

## Padrões e mecanismos

`Miner` aplica o padrão estrutural GoF Facade. A arquitetura modular segue a ideia de portas e adaptadores. O registro por instância associa nomes a coletores, e a injeção de dependências compõe as extensões. `Protocol` e a iteração sobre `Iterable` são mecanismos de Python. Adaptadores concretos e estratégias de filtragem pertencem a etapas futuras.
