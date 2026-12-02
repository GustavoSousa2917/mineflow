# Exportação JSON e CSV

## API

A exportação é explícita e usa o resultado já coletado, inclusive quando seu estado é `EMPTY`, `PARTIAL` ou `FAILED`. Ela preserva a ordem dos registros, o estado e as datas da coleta original. A exportação bem-sucedida de um resultado parcial mantém o estado `PARTIAL`.

```python
from mineflow import CSVExporter

(json_path,) = result.export("results/commits.json")
csv_path, sidecar = result.export(
    "results/commits.csv",
    exporter=CSVExporter(mode="interchange"),
)
manifest_path = result.export_manifest("results/execution.json")
```

O diretório de destino deve existir. `export(path, *, format=None, overwrite=False, include_manifest=True, exporter=None)` devolve uma tupla de caminhos absolutos na ordem de publicação. O formato oficial é inferido por extensão `.json` ou `.csv`, sem distinção de caixa. `format="json"` ou `format="csv"` torna a escolha explícita e permite um nome sem extensão. Uma extensão presente precisa corresponder ao formato oficial escolhido. Formatos desconhecidos e conflitos geram `ExportFormatError`. `format` e `exporter` são mutuamente exclusivos.

JSON inclui o manifesto no documento principal. CSV publica `nome.manifest.json` como segundo arquivo. `include_manifest=False` elimina o manifesto embutido ou auxiliar. O JSON principal conserva o estado no cabeçalho. No CSV, estado e falhas são persistidos apenas no manifesto auxiliar. `export_manifest(path, *, overwrite=False)` publica apenas o manifesto como JSON e retorna um `Path`. Aceita `.json` ou um nome sem extensão.

### Exportadores personalizados

`Exporter` é um protocolo estrutural. Implemente `write(result, stream, /, *, include_manifest)`, escreva no fluxo de texto fornecido e devolva `None`. O fluxo já está aberto em UTF-8. O publicador fica responsável por fechá-lo e publicar os arquivos. Um exportador personalizado recebe `include_manifest=False`. Se o chamador solicitar manifesto na API do resultado, a MineFlow cria o auxiliar JSON. A extensão do destino fica a critério do consumidor. O contrato de escrita também permite selecionar instâncias configuradas de `JSONExporter` e `CSVExporter`. Extensões são código Python confiável e respondem pelo formato e pela interpretação dos valores que leem.

```python
class CountExporter:
    def write(self, result, stream, /, *, include_manifest):
        stream.write(f"{len(result.records)}\n")


result.export("results/count.demo", exporter=CountExporter())
```

## Esquema JSON 1.0

A versão do esquema é independente de `0.1.0`, a versão da biblioteca. O documento principal tem `schema_version`, `kind="collection"`, `resource`, `status`, `record_count`, `records` e, quando solicitado, `manifest`. O manifesto independente tem `schema_version`, `kind="manifest"` e `manifest`. Quando auxiliar, o objeto separado `export` indica formato, quantidade de registros exportados e, no CSV, modo. O objeto `manifest` mantém a identificação da execução, versão da biblioteca, fonte, repositório, revisão, solicitação, filtros, enriquecimentos, limites, proveniência, datas, contagens, estado, falhas e limitações disponíveis no modelo original. Nenhuma data de exportação é introduzida.

- Listas e tuplas viram arrays. Strings Unicode, booleanos, números finitos e `None` mantêm sua semântica JSON. Um campo ausente é omitido.
- `CollectionStatus` usa seu valor textual. `datetime` usa ISO 8601 e mantém o deslocamento original, quando presente. `UUID` usa sua representação textual.
- `CollectionContext`, `CollectionFailure`, `CollectionRequest`, `EnrichmentAttempt` e `ExecutionManifest` usam os campos declarados nos modelos. O manifesto inclui também suas contagens derivadas. Dataclasses arbitrárias, conjuntos, bytes, chaves que não sejam `str` nativas, ciclos, objetos arbitrários e números não finitos geram `ExportSerializationError`.
- A ordem dos registros e a ordem de iteração dos mapeamentos são preservadas. Exportar o mesmo resultado imutável com as mesmas opções produz a mesma representação. Execuções diferentes podem ter UUIDs e datas diferentes.

### Gramática para bytes de caminhos

As strings com os substitutos U+DC80 a U+DCFF produzidos por `surrogateescape` são codificadas como:

```json
{"$mineflow":"surrogateescape","base64":"YS//"}
```

O campo `base64` usa Base64 padrão. Por exemplo, os bytes `b"a/\xff"` são representados por `YS//`. A decodificação `base64.b64decode(envelope["base64"], validate=True)` recupera os bytes originais. Para voltar à string Python, decodifique com UTF-8 e `surrogateescape`. Substitutos fora da faixa documentada são rejeitados.

Quando um mapeamento possui a chave reservada `$mineflow` ou chaves com `surrogateescape`, sai como `{"$mineflow":"mapping","entries":[[chave,valor],...]}`. As chaves e valores das entradas seguem a mesma gramática recursiva. Isso separa envelopes de mapeamentos fornecidos pelo consumidor. Strings comuns que apenas se parecem com um envelope continuam strings. O arquivo todo permanece UTF-8 válido.

## CSV

Cada registro gera uma linha lógica. O cabeçalho usa a ordem de `fields` quando a projeção é explícita e, nos demais casos, a união das chaves na ordem da primeira ocorrência. Um resultado construído manualmente com campos fora da projeção declarada gera `ExportSerializationError`. Um resultado vazio com projeção mantém o cabeçalho solicitado. Uma tabela sem colunas escreve um cabeçalho vazio e uma linha vazia por registro. Use `csv.reader` para interpretar essas linhas, pois alguns leitores de dicionários ignoram linhas vazias.

| Valor | Token no modo `interchange` |
| --- | --- |
| Campo ausente | Célula de comprimento zero |
| Nulo | `null` |
| String vazia | `""` |
| Booleano e número | `true`, `false` ou número JSON |
| Texto, inclusive semelhante a um número | String JSON, como `"12"` |
| Estrutura ou caminho não UTF-8 | JSON com a gramática acima |

Os cabeçalhos também são tokens JSON de string ou de caminho. Leia primeiro com `csv.reader` e depois decodifique células preenchidas e cabeçalhos com `json.loads`. As convenções preservam quebras de linha, tabs, aspas, vírgulas e Unicode, inclusive em patches e snapshots. O JSON escapa controles no arquivo, e a leitura recompõe os caracteres. Para campos grandes, leitores como o `csv` do Python podem exigir configurar `csv.field_size_limit`.

O modo padrão `spreadsheet` acrescenta um apóstrofo antes de todos os cabeçalhos e tokens de valores textuais, inclusive datas, UUIDs e estados serializados como strings. A proteção vale para textos iniciados por `=`, `+`, `-`, `@`, espaços, tabs ou outros controles. Números reais permanecem tokens numéricos, e estruturas começam por chaves ou colchetes JSON. A transformação acontece na exportação, e os registros ficam intactos. O marcador reduz o risco em planilhas que o interpretam como texto. Aplicativos de planilha podem remover marcadores, inferir tipos ou alterar valores. Para intercâmbio fiel use `CSVExporter(mode="interchange")` e leia com um parser CSV e JSON. Tenha cuidado ao abrir arquivos não confiáveis em planilhas.

## Publicação, falhas e privacidade

Cada saída é preparada em um temporário no próprio diretório de destino, escrito em UTF-8, sincronizado e fechado antes da publicação. Sem sobrescrita, a publicação usa um hard link que recusa destinos criados após a verificação inicial. O sistema de arquivos precisa suportar essa operação. Com `overwrite=True`, a publicação substitui atomicamente a entrada de destino. Links simbólicos no destino contam como existentes. A sobrescrita substitui o link em si, preservando o arquivo apontado. Links nos diretórios pais são resolvidos antecipadamente. Use diretórios de destino confiáveis.

Quando há manifesto auxiliar, ambos os arquivos são preparados antes da primeira publicação. O principal é publicado primeiro. Se o segundo falhar, o principal permanece e `ExportError.published_paths` lista os arquivos publicados. A atomicidade vale por arquivo, e o par pode exigir recuperação manual após falha ou interrupção. Os temporários são limpos ao sair. Diretórios ausentes não são criados.

Conflitos de entrada geram `ExportConflictError`. Destinos inválidos geram `ExportDestinationError`. Erros operacionais ao escrever ou publicar geram `ExportWriteError`. Valores não representáveis geram `ExportSerializationError`. Violações de contrato e erros inesperados de extensões propagam após a limpeza. As falhas de exportação não alteram o resultado da coleta.

A exportação processa registros um por vez, com memória adicional para o registro ou linha em processamento, os cabeçalhos e o manifesto. Os arquivos temporários exigem espaço para todas as saídas antes da publicação. Os resultados de coleta continuam materializados. Patches e snapshots podem conter segredos, dados pessoais e código proprietário. Selecione os campos necessários, revise o material e proteja o armazenamento e o compartilhamento.

## Exemplos executáveis

```bash
mkdir -p results
.venv/bin/python examples/export_commits.py /caminho/do/repo results/commits.json --prefix refactor:
.venv/bin/python examples/export_commits.py /caminho/do/repo results/commits.csv --format csv --interchange
.venv/bin/python examples/custom_collector.py --output results/releases.json
```

O exemplo Git exporta mesmo quando a coleta é parcial e indica a falha no manifesto. Um limite como `--max-blob-bytes 8` pode produzir `PARTIAL` quando um arquivo selecionado ultrapassar esse tamanho. O exemplo mostra apenas estado, contagem e caminhos de saída.
