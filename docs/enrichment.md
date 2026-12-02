# Enriquecimento sob demanda

## API e ordem

Use `Miner.register_enricher(resource, names, enricher)` para registrar uma operação na instância. Uma operação pode oferecer um nome ou uma sequência de nomes. Cada par recurso/nome tem um único registro. Duplicatas no registro geram `ConfigurationError`. Em `CollectionRequest(..., include=[...])`, nomes duplicados e nomes sem registro para o recurso geram `InvalidRequestError`. O lote inteiro é validado antes da resolução da revisão. O `CommitEnricher` aceita apenas o recurso `commits`, os nomes `diff` e `changed_files` e um `LocalGitProvider`. Extensões podem oferecer `validate_registration(resource, names, provider)` para validar compatibilidade no registro. Essa validação deve ocorrer sem acesso à fonte.

```python
from mineflow import CollectionRequest, Miner
from mineflow.collectors import CommitCollector
from mineflow.enrichers import CommitEnricher
from mineflow.providers import LocalGitProvider

miner = Miner(
    "repo-publico",
    LocalGitProvider("./repo"),
    collectors={"commits": CommitCollector()},
)
enricher = CommitEnricher()
miner.register_enricher("commits", enricher.names, enricher)
result = miner.collect(
    CollectionRequest(
        "commits",
        filters={"op": "startswith", "field": "subject", "value": "refactor:"},
        include=["diff", "changed_files"],
        fields=["sha", "subject", "diff", "changed_files"],
    )
)
```

`include` escolhe o trabalho a executar. `fields` escolhe quais campos retornar, inclusive os enriquecidos. Projetar um campo sem solicitá-lo em `include` não inicia trabalho adicional. Um campo solicitado e excluído da projeção ainda é calculado e registrado no manifesto.

O núcleo valida os filtros declarativos e os normaliza em uma expressão imutável. Após resolver a revisão, coleta os registros básicos, filtra, enriquece os aceitos e projeta os campos. Filtros enxergam somente dados básicos. Um registro descartado não dispara operações de enriquecimento.

`Enricher` é um protocolo estrutural. `enrich(context, provider, record, include)` retorna um mapeamento com os nomes recebidos e respectivos objetos `Enrichment`. O registro básico de entrada é superficialmente somente leitura. Valores internos podem ser compartilhados e devem ser tratados como somente leitura. Enriquecedores independentes veem os mesmos dados básicos e não dependem da saída uns dos outros. Grupos executam pela primeira ocorrência no `include`, com os nomes de cada grupo em ordem de solicitação. Para compartilhar preparação entre vários campos, registre-os juntos. Nomes que colidem com campos básicos geram `TypeError` antes de executar o enriquecedor daquele registro, pois o núcleo conhece o esquema somente quando lê o registro.

O exemplo `python examples/custom_collector.py` demonstra um enriquecedor sintético. O comando `python examples/enrich_commits.py CAMINHO --ref HEAD --prefix refactor:` mostra arquivos alterados e razões de indisponibilidade. Exibe o tamanho do patch sem imprimir seu conteúdo ou selecionar campos de e-mail.

## Comparação Git

| Commit | Política no manifesto | Base |
| --- | --- | --- |
| Raiz | `empty_tree` | Árvore vazia resolvida pelo Git com `--root`. `base=None` representa a ausência de pai. |
| Um pai | `parent` | SHA completo do pai. |
| Merge | `first_parent` | SHA completo do primeiro pai, na ordem gravada no commit. |

A comparação recebe o SHA do registro e jamais consulta novamente uma referência móvel para escolher o commit. Isso funciona com SHA-1 e SHA-256. Em histórico shallow, um pai declarado precisa estar disponível localmente. Caso contrário, `shallow_base_unavailable` identifica a indisponibilidade e o manifesto preserva o SHA do pai.

Os campos `source_before` e `source_after` recuperam conteúdo histórico por ID de blob, independentemente do patch. [API, estados e limites](source-snapshots.md)

O campo `diff` é um patch textual UTF-8 do Git, com três linhas de contexto. Um patch vazio é `""`. Um arquivo reconhecido como binário pelo Git aparece apenas com metadados e indicação de binário. Bytes de controle não textuais ou uma codificação de patch inválida resultam em `non_text_patch`. O campo `changed_files` combina a saída `--raw` e `--numstat` delimitada por NUL. Uma comparação sem alterações devolve `()`.

## Arquivos modificados

| Campo | Tipo e interpretação |
| --- | --- |
| `old_path`, `new_path` | `str \| None`. O lado inexistente em adição ou remoção é nulo. UTF-8 com `surrogateescape` preserva caminhos com bytes que não formam UTF-8. |
| `change_type` | `str`, um de `added`, `deleted`, `modified`, `renamed`, `type_changed` ou `mode_changed`. |
| `similarity` | `int \| None`. Percentual informado pelo Git quando detecta renomeação. |
| `additions`, `deletions` | `int \| None`. Contagem do Git, inclusive zero quando informado. Binários e mudanças envolvendo gitlinks têm contagem nula. |
| `is_binary` | `bool \| None`. Reflete a classificação do Git e seus atributos versionados. É nulo para mudanças envolvendo gitlinks. |
| `old_mode`, `new_mode` | `str \| None`. Modo octal em seis dígitos. `120000` indica link simbólico, `160000` indica gitlink e o lado inexistente é nulo. |

O Git compara com limiar de **50%** para renomeações, inclusive origens vazias. A detecção de cópias está fora do escopo. Links simbólicos são tratados como objetos Git. Submódulos são representados pelo gitlink, sem inspecionar seu histórico. O estado `mode_changed` indica mudança de modo com o mesmo objeto.

## Limites, segurança e falhas

| Configuração de `CommitEnricher` | Padrão | Aplicação |
| --- | --- | --- |
| `max_diff_bytes` | 1 MiB | Limite de stdout para o patch, combinado com o limite geral pela menor configuração. |
| `max_files` | 1.000 | Limite de entradas da lista estruturada, aplicado ao interpretar stdout já limitado. |
| `max_output_bytes` | 8 MiB | Limite de stdout de cada comando que produz patch ou metadados. |
| `timeout` | 30 s | Prazo por subprocesso de enriquecimento, incluindo a preparação. A coleta básica segue o timeout do provedor. |

No ambiente POSIX, a leitura de stdout para as comparações é limitada durante a execução. Ao exceder o limite, o adaptador encerra o processo e descarta a saída parcial. O manifesto explicita o teto efetivo de patch em `patch_stdout_bytes`. A localização dos objetos tem um teto de 64 KiB, e a verificação silenciosa de um pai shallow tem teto de um byte. O limite de arquivos é aplicado no parser, e nenhum valor é truncado silenciosamente. Esses limites não abrangem o consumo interno de memória do Git, a travessia básica do histórico ou a memória acumulada dos resultados e manifestos.

A preparação cria um diretório administrativo temporário sem índice, sem configuração local do repositório analisado e sem remotos. O Git lê o banco de objetos existente e os atributos versionados fixados no SHA. Configurações globais e atributos globais ou de sistema ficam isolados. O adaptador bloqueia substituição de objetos, busca preguiçosa e transportes. Diff externo, textconv e filtros externos ficam fora do caminho de comparação. O diretório analisado permanece intacto, e o diretório temporário é removido ao sair. O patch pode conter segredos do histórico. O consumidor é responsável por armazenar, revisar e compartilhar esse conteúdo.

Quando um enriquecimento falha por inteiro, seu campo fica **ausente**. Um campo parcialmente recuperado permanece presente e registra `incomplete` na tentativa. O contador `partial_enrichments` distingue esses campos dos concluídos e dos indisponíveis. Um enriquecimento bem-sucedido pode retornar explicitamente `None`, uma string vazia ou uma sequência vazia. O núcleo preserva os metadados básicos e os enriquecimentos concluídos, continua com os demais grupos e registros e retorna `PARTIAL` se entregou registros com enriquecimento incompleto. `FAILED` permanece reservado para falhas sem registros entregues. Erros inesperados e violações do contrato propagam. Uma falha posterior da coleta permanece como falha principal, com as indisponibilidades de enriquecimento preservadas separadamente.

## Manifesto e reprodutibilidade

O manifesto mantém o `include` normalizado, os limites por nome e um `EnrichmentAttempt` por campo solicitado em cada registro aceito. Um enriquecedor personalizado pode declarar uma propriedade `limits` com números positivos e chaves públicas. O registro copia esses parâmetros. Mantenha a configuração do enriquecedor coerente com o registro durante a execução.

Cada tentativa registra o índice zero-based do registro entregue, o campo, a política, a referência, a base e o motivo de indisponibilidade quando houver. Os contadores `completed_enrichments` e `unavailable_enrichments` contam campos. `enriched_count` conta registros com todos os campos solicitados concluídos. Os contadores de filtragem mantêm a semântica anterior e `record_count` coincide com os registros entregues. O manifesto guarda somente identificadores e parâmetros públicos, sem payload, caminho local ou stderr. O número de tentativas em memória cresce com o produto entre registros aceitos e campos solicitados. Os limites do Git não restringem esse crescimento.

Para reproduzir o resultado de Git, preserve a revisão, a disponibilidade dos objetos, a versão do Git e os parâmetros do enriquecedor. Para extensões próprias, preserve também seu código, parâmetros e estado externo. A análise semântica e o streaming completo pertencem a etapas posteriores.

Para serializar registros e proveniência, veja [exportação JSON e CSV](exporting.md).
