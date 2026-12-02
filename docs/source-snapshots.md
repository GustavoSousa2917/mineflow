# Conteúdo histórico de arquivos

## API e seleção

Registre `CommitEnricher` no recurso `commits` e solicite `source_before`, `source_after` ou ambos em `CollectionRequest.include`. A projeção em `fields` continua independente. O núcleo filtra os commits antes do enriquecimento. Campos históricos não podem ser usados nos filtros desta etapa.

```python
from mineflow import CollectionRequest, Miner
from mineflow.collectors import CommitCollector
from mineflow.enrichers import CommitEnricher
from mineflow.providers import LocalGitProvider

miner = Miner(
    "meu-repositorio",
    LocalGitProvider("./repo", ref="main"),
    collectors={"commits": CommitCollector()},
)
enricher = CommitEnricher(source_extensions=[".py", ".toml"])
miner.register_enricher("commits", enricher.names, enricher)
result = miner.collect(
    CollectionRequest(
        "commits",
        filters={"op": "startswith", "field": "subject", "value": "refactor:"},
        include=["source_before", "source_after"],
        fields=["sha", "source_before", "source_after"],
    )
)
```

`source_extensions` é uma sequência de sufixos literais iniciados por ponto e é copiada na configuração. A sequência vazia seleciona todas as alterações. A comparação é sensível a maiúsculas, e a alteração é selecionada se pelo menos um dos caminhos antigo e novo terminar em um dos sufixos. Assim, renomear `antes.py` para `depois.txt` seleciona a mudança inteira. Alterações excluídas são omitidas. Uma seleção sem correspondência devolve uma tupla vazia para cada lado solicitado e é bem-sucedida.

Solicitar um lado carrega apenas os blobs desse lado. A detecção de renomeações do Git pode consultar os dois lados para identificar a alteração. As consultas de conteúdo usam os IDs fornecidos por `diff-tree --raw -z`. Quando `changed_files` também foi solicitado e concluído, a mesma listagem fornece os IDs. Se o comando com `--numstat` falhar, a recuperação pode tentar o formato raw sem estatísticas. A recuperação não exige patch textual.

## Associação e comparação

A base é o pai de um commit convencional, o primeiro pai de um merge ou a árvore vazia em um commit raiz. Com pai shallow ausente, toda a comparação fica indisponível e nenhum arquivo é inferido. Nenhuma consulta usa HEAD após a resolução do contexto. SHA-1 e SHA-256 são suportados.

Cada campo retornado é uma tupla de mapeamentos. `change_index` e o par `old_path` e `new_path` identificam a mesma alteração nos dois lados. O índice começa em zero na listagem integral, antes da seleção, e corresponde a `changed_files` se este estiver presente. Renomeações preservam os dois caminhos. UTF-8 com `surrogateescape` preserva bytes de caminhos inválidos sem substituição.

| Chaves | Tipos e significado |
| --- | --- |
| `change_index` | `int` com o índice da alteração no commit. |
| `old_path`, `new_path`, `path` | `str \| None`. O par de caminhos identifica a alteração e `path` é o caminho do lado solicitado. |
| `revision` | `str \| None`. SHA do commit associado ao lado. É nulo na base de um commit raiz. |
| `object_id`, `blob` | `str \| None`. ID registrado na árvore e ID esperado do blob para arquivos e links. Um gitlink tem `object_id` e `blob=None`. |
| `mode`, `kind` | `str \| None`. Modo octal e tipo `file`, `symlink` ou `gitlink` quando reconhecido. |
| `state`, `reason` | `str` e `str \| None`. Estado e motivo detalhado. |
| `size_bytes` | `int \| None`. Tamanho do objeto quando conhecido. |
| `encoding`, `content` | `str \| None`. Nos estados disponíveis são, respectivamente, `utf-8` e o texto integral. |

O texto é decodificado em UTF-8 estrito, sem descarte de bytes ou normalização de quebras de linha. NUL, DEL e outros controles ASCII, exceto TAB, LF e CR, levam ao estado `binary`. Um conteúdo sem esses controles que falhe na decodificação é `unsupported_encoding`. A heurística identifica alguns formatos binários, e UTF-8 válido por si só não comprova que o texto seja código-fonte.

Links simbólicos retornam apenas o texto armazenado no blob do link. Submódulos são apresentados como `gitlink` sem consulta ao seu conteúdo. Um ponteiro Git LFS é lido como qualquer blob textual. O objeto externo referenciado permanece fora da recuperação.

| Estado | Resultado |
| --- | --- |
| `available` | Conteúdo integral. Um arquivo vazio tem `content=""` e `size_bytes=0`. |
| `not_present` | Inexistência esperada, como o lado anterior de uma adição ou o posterior de uma remoção. |
| `binary`, `unsupported_encoding`, `unsupported_type` | Objeto sem texto recuperável pela política atual. |
| `unavailable` | Objeto ausente ou falha operacional, incluindo timeout. |
| `limit_exceeded` | A política de limites impediu a recuperação integral, sem truncamento. |

`available` e `not_present` são resultados concluídos. Os demais estados sinalizam um campo incompleto com seus resultados válidos preservados. A indisponibilidade da comparação inteira omite o campo e registra seu motivo. Ambos os tipos de falha produzem `PARTIAL` quando existem registros entregues. Erros inesperados propagam.

## Limites, segurança e rastreabilidade

| Configuração de `CommitEnricher` | Padrão |
| --- | --- |
| `max_blob_bytes` | 1 MiB por blob |
| `max_snapshot_files` | 100 alterações com pelo menos um lado solicitado que seja arquivo ou link, por commit |
| `max_snapshot_bytes` | 8 MiB por commit, compartilhados entre os lados solicitados |
| `max_output_bytes` | 8 MiB por subprocesso de comparação ou conteúdo |
| `timeout` | 30 segundos por subprocesso |

A alocação do orçamento segue a ordem da listagem raw do Git. Dentro de cada alteração, o lado anterior tem prioridade sobre o posterior quando ambos são solicitados, independentemente da ordem em `include`. O manifesto apresenta as tentativas na ordem solicitada em `include`. Os limites de quantidade e bytes deixam entradas explícitas com `limit_exceeded`.

- **Objetos consultados.** Tipo e tamanho são consultados antes de autorizar a leitura. A consulta pode ser reaproveitada para o mesmo ID durante o commit. A listagem mantém o limite geral `max_files` da comparação (1.000 por padrão), anterior à seleção.
- **Bytes recuperados.** Bytes efetivamente lidos do blob são limitados durante a leitura. Depois da leitura, o tamanho e o hash Git do objeto são verificados. Divergências indicam indisponibilidade por inconsistência do objeto.
- **Orçamento por commit.** Cada lado autorizado consome o tamanho declarado, inclusive quando o texto já está em cache ou a tentativa posterior falha ou retorna conteúdo fora da política textual. Objetos ausentes ou rejeitados antes da autorização e lados inexistentes não consomem esse orçamento. Os dois lados compartilham um único saldo.
- **Bytes retidos e memória.** Apenas blobs que passam pela validação e política textual ficam disponíveis como texto. Um mesmo texto pode ser reutilizado por mais de uma alteração sem outra leitura do objeto. O limite contabiliza bytes do blob original. Outros custos incluem strings Python, listagem, resultados acumulados e proveniência por arquivo. A consulta de tipo e tamanho tem teto auxiliar de 128 bytes, limitado por `max_output_bytes`. A biblioteca mantém os resultados em memória e não impõe teto global.

O provedor consulta objetos diretamente em uma área administrativa temporária isolada e de leitura. O banco de objetos original e os bancos alternativos são usados sem gravar referências, índice ou objetos. Replace refs, transportes, lazy fetch, ferramentas externas e conversões ficam desabilitados. Timeout e interrupção encerram o subprocesso e liberam a área temporária. A recuperação pode encontrar credenciais, dados pessoais e código proprietário. O consumidor é responsável pela proteção, revisão e distribuição do conteúdo.

O manifesto inclui a revisão da coleta, a política de comparação, os limites, o sufixo de seleção, a codificação, quantidades por lado quando a comparação é enumerável e diagnósticos com índice da alteração, ID, estado, tamanho e motivo. Texto, patches, caminhos dos arquivos e dados administrativos ficam fora desses diagnósticos. A proveniência por arquivo cresce com a quantidade de entradas selecionadas. Para reprodução, preserve também a disponibilidade local dos objetos, a versão do Git e os filtros utilizados.

```bash
.venv/bin/python examples/source_snapshots.py /caminho/do/repo --ref HEAD --prefix refactor: --extension .py
```

O exemplo mostra caminhos, tamanhos e estados. Para simular recuperação parcial em um arquivo que exceda 16 bytes, use `--max-blob-bytes 16`. O texto integral só é exibido com `--show-content`.


## Implicações para exportação

Um caminho pode conter substitutos Unicode isolados introduzidos por `surrogateescape`. Em Python, `path.encode("utf-8", "surrogateescape")` recupera os bytes originais. Sistemas que exigem texto Unicode válido podem rejeitar substitutos isolados, inclusive quando escapados em JSON. Um futuro exportador deverá documentar uma representação reversível, como Base64 dos bytes do caminho quando necessário, com identificação explícita da codificação. Em CSV, o quoting resolve separadores e quebras de linha, mas a codificação dos bytes do caminho exige política própria. Descartar ou substituir bytes confundiria caminhos diferentes.
