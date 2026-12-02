# Arquitetura

A fundação contém a raiz do pacote e seu atributo de versão. As responsabilidades, os contratos e os diagramas abaixo descrevem a evolução planejada.

## Responsabilidades

| Componente planejado | Responsabilidade |
| --- | --- |
| `Miner` | Fachada pública. Resolve a fonte e o coletor, valida a solicitação e coordena a coleta. |
| Coletor | Extrai registros de um tipo e os normaliza conforme o contrato desse tipo. |
| Adaptador de fonte | Encapsula acesso ao Git local ou a um serviço remoto. Traduz erros da integração e fornece operações requeridas pelo coletor. |
| Filtro | Avalia a inclusão de um registro. A composição de filtros preserva uma semântica explícita para AND, OR e NOT. |
| Resultado | Expõe registros, manifesto e estado de conclusão. Encaminha a exportação ao serializador do formato escolhido. |
| Aplicação consumidora | Interpreta os registros e aplica suas regras de domínio, inclusive critérios de evidência científica. |

O núcleo depende dos contratos. Os adaptadores traduzem operações da fonte para esses contratos. A entrada pública poderá compor componentes padrão e receber componentes fornecidos pelo consumidor nos pontos de extensão.

```mermaid
flowchart LR
    Consumer[Aplicação consumidora] --> Miner["API pública · Miner"]
    Miner --> Core["Núcleo · operação de coleta"]
    Core --> Contracts["Contratos · coletor, filtro e acesso à fonte"]
    Collector[Coletor] -. implementa .-> Contracts
    Adapter[Adaptador de fonte] -. implementa .-> Contracts
    Adapter --> Git[Git local]
    Adapter --> Remote[Serviço remoto]
    Core --> Result[Resultado e manifesto]
    Result --> Export[Exportação JSON ou CSV]
```

## Contratos planejados

- `Miner.collect` recebe o tipo de registro, os filtros e os campos de enriquecimento. Deve rejeitar tipos, capacidades e opções incompatíveis com uma mensagem compreensível.
- O coletor recebe o contexto da coleta e o adaptador de que precisa. Produz registros normalizados incrementalmente. Os campos e a identidade dos registros serão especificados por tipo.
- O adaptador recebe uma referência de repositório e oferece as operações necessárias à capacidade em uso. Os detalhes de execução de Git, HTTP, autenticação e paginação ficam nos adaptadores correspondentes.
- O filtro recebe um registro e retorna uma decisão booleana. Campos necessários à filtragem devem ser obtidos antes de aplicar o filtro. O enriquecimento opcional pode ser adiado até a seleção dos registros.
- O resultado fornece acesso aos registros e ao manifesto. O manifesto declara escopo, parâmetros, versões, revisões resolvidas e estado. Uma interrupção deve ser sinalizada explicitamente antes que uma exportação seja tratada como completa. O ciclo de vida e a possibilidade de reiterar registros serão definidos quando a coleta for implementada.

```mermaid
classDiagram
    class Miner {
        +collect(kind, filters, include) MiningResult
    }
    class Collector {
        <<interface>>
        +collect(context, source) Iterator
    }
    class SourceAdapter {
        <<interface>>
    }
    class RecordFilter {
        <<interface>>
        +matches(record) bool
    }
    class MiningResult {
        +export(path)
    }
    class Manifest
    Miner ..> Collector
    Miner ..> RecordFilter
    Miner ..> MiningResult
    Collector ..> SourceAdapter
    MiningResult *-- Manifest
```

```mermaid
sequenceDiagram
    actor Consumer as Consumidor
    participant Miner
    participant Collector as Coletor de commits
    participant Git as Adaptador Git local
    participant Filter as Filtro
    participant Result as Resultado
    Consumer->>Miner: collect(commits, filters, include)
    Miner->>Collector: solicitar registros
    loop commits no escopo resolvido
        Collector->>Git: obter dados básicos
        Git-->>Collector: dados do commit
        Collector-->>Miner: registro normalizado
        Miner->>Filter: avaliar registro
        Filter-->>Miner: decisão
        opt registro selecionado com enriquecimento solicitado
            Miner->>Collector: enriquecer registro
            Collector->>Git: obter diferenças e arquivos
            Git-->>Collector: dados adicionais
            Collector-->>Miner: registro enriquecido
        end
    end
    Miner-->>Consumer: resultado com manifesto
    Consumer->>Result: export(path)
```

## Mecanismos avaliados

Facade concentra o uso público em `Miner`. Adapter encapsula integrações. Strategy permite filtros substituíveis quando existirem alternativas reais. Iterator reduz a necessidade de carregar registros simultaneamente na memória. Registry será avaliado ao introduzir coletores personalizados. Injeção de dependências por composição permite testar coletores e filtros com fontes controladas sem introduzir um contêiner.
