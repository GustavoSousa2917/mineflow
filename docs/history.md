# Histórico de arquivos e observações

```python
from mineflow import Observation, file_history, observe_history

history = file_history(
    "/caminho/git",
    ["src/demo.py"],
    start="v1",
    end="main",
    include=["source_before", "source_after"],
    max_commits=500,
)
observations = observe_history(
    history,
    lambda record: Observation(
        "present"
        if any(change["new_path"] for change in record["matched_changes"])
        else "absent"
    ),
    entity="src/demo.py",
)
```

`file_history` resolve os dois extremos para SHAs, verifica que o início está na cadeia de primeiros pais do fim e inspeciona o intervalo **(início, fim]**, do mais novo ao mais antigo pela cadeia Git. Merges são comparados com o primeiro pai, incluindo alterações trazidas pelo merge. Commits internos da branch lateral não aparecem separadamente. Datas de autoria e registro não determinam ancestralidade. Quando repositórios shallow não permitem comprovar o intervalo, o resultado sinaliza falha.

Informe os caminhos relativos relevantes no extremo final, incluindo caminhos de arquivos excluídos que deseja investigar. A consulta casa os caminhos antigo e novo. Com `follow_renames=True`, acompanha para trás as renomeações reconhecidas pelo Git. Histórias que reutilizam o mesmo nome, renomeações ambíguas, mudanças simultâneas e merges podem exigir interpretação do consumidor. Se faltar informação sobre alterações de um commit, ele aparece com `history_state="unavailable"`, e a continuidade de caminho conhecida para registros mais antigos fica incerta. A consulta usa Git apenas em leitura e preserva os campos e políticas de enriquecimento existentes.

Cada registro observado inclui `matched_changes` para mostrar por que foi selecionado. `changed_files` é sempre solicitado. Os demais enriquecimentos são opcionais e executados durante a varredura, inclusive para commits que não correspondem ao caminho. O limite de commits padrão é 10.000. Saídas e manifestos são materializados. Para grandes históricos, recorte a janela ou solicite enriquecimentos menores. A seleção de caminhos é registrada no manifesto, portanto use apenas critérios que possam ser compartilhados.

`observe_history` recebe qualquer resultado com registros identificados por `sha` na ordem declarada em `newest_first`. Avalia do mais antigo para o mais novo. A função do consumidor retorna `Observation("present")`, `Observation("absent")` ou `Observation("unavailable")`. Pode incluir `event="evento-do-consumidor"` para encerrar a observação. Registros com histórico indisponível são automaticamente indisponíveis ao observador. O consumidor decide critérios de presença, ausência e evento. O manifesto registra a última revisão processada, a última observação conclusiva, o fim previsto e a quantidade de indisponibilidades. Sem evento e com última observação conclusiva presente, registra censura à direita naquele ponto confirmado. Uma observação indisponível não estende o período confirmado.

O exemplo integrado pode ser executado inteiramente offline com `python examples/advanced_mining.py /caminho/git SHA_INICIAL src/demo.py --output results/evidence.json`. Prepare o diretório de saída antes de executar. O exemplo reúne commits locais enriquecidos, PRs, issues e comentários sintéticos, histórico e os manifestos das respectivas operações.
