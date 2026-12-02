# GoF Research

Aplicação independente para auxiliar o estudo **Quando os padrões de projeto são introduzidos? Um Estudo de Refatorações em Projetos Open Source.** O método é mineração de repositórios de software.

- **RQ1** — Que evento(s) marca(m) a introdução de padrões GoF durante refatorações em projetos Open Source?
- **RQ2** — Por quanto tempo as mudanças introduzidas são válidas?
- **RQ3** — Por quais motivos resolveu-se introduzir padrões GoF durante refatorações de código?

## Seleção e fases

Os pesquisadores selecionam repositórios públicos e Open Source com licença e histórico acessível. O recorte usa commits cuja mensagem começa literalmente com `refactor:`. O material para avaliação inclui PRs e issues relacionados quando disponíveis, convenções de mensagens e snapshots anterior e posterior. Caminhos, linguagens e limites temporais são configuráveis. O protocolo fornecido deixa os critérios de exclusão em aberto. As exclusões configuradas são registradas como decisões operacionais pendentes de aprovação, junto de casos incluídos, pendentes ou indisponíveis. A elegibilidade pode ser anotada com `--eligibility-note`.

```bash
mkdir -p results/study results/documentary results/follow
python -m applications.gof_research --phase collect --git /caminho/repo \
  --repository owner/repo --ref SHA_ANALISE --language python --output results/study
python -m applications.gof_research --phase documentary \
  --candidates results/study/candidates.json --candidate-id ID \
  --output results/documentary
python -m applications.gof_research --phase review \
  --candidates results/study/candidates.json --reviews results/reviewer-input.json \
  --documentary results/documentary/rq3-evidence.json --output results/study
python -m applications.gof_research --phase follow --git /caminho/repo \
  --candidates results/study/confirmed.json --candidate-id ID --ref SHA_FINAL \
  --observations results/observer-input.json --output results/follow
python -m applications.gof_research --demo --output results/gof-demo
```

Substitua os identificadores nos comandos pelos produzidos na fase anterior. Para vários repositórios, use `--config arquivo.json` na fase de coleta. O arquivo contém uma lista de objetos com `git`, `repository`, `ref` e campos opcionais `start`, `end`, `paths`, `exclude_paths`, `languages` e `eligibility_note`. Cada configuração gera um subdiretório numerado. Prefira SHAs no arquivo. A MineFlow resolve a referência inicial e registra o SHA efetivamente coletado. Aplique `--path` e `--exclude-path` por igualdade em um dos lados da mudança; a lista de linguagens é um recorte por extensão, com Python como padrão. Para usar só o checkpoint na fase documental, omita `--git`. Cada nova fase ou repetição deve ter destino livre de colisões.

## Análise estática e revisão

O único detector integrado sinaliza **Observer em Python**. Usa `ast.parse`, sem importar ou executar código do repositório. Procura uma lista inicializada no objeto, um método que registra um argumento nessa lista e outro que percorre a mesma lista chamando `update` em seus elementos. É um indício sintático limitado a um formato. A API da aplicação aceita detectores adicionais em `collect(..., detectors=...)` que recebem uma AST e produzem `Signal`. Java, JavaScript, TypeScript, C#, C e C++ podem entrar na seleção para revisão manual.

As duas versões do arquivo distinguem indício novo, indício removido, indício existente ou idêntico, análise inconclusiva e revisão manual. Menções a nomes de padrões são outra classe de evidência. Um indício existente com blob diferente pede inspeção humana para distinguir modificação do padrão de uma edição sem impacto. Menções, candidatos e remoções sugeridas nunca contam como confirmações.

O arquivo de entrada da revisão é uma lista JSON. Cada item documenta uma decisão independente. Exemplo sintético:

```json
{
  "candidate_id": "ID",
  "reviewer": "reviewer-a",
  "decision": "confirmed_introduction",
  "pattern": "Observer",
  "event_category": "categoria-definida-pelo-protocolo",
  "justification": "Justificativa da comparação",
  "before_evidence": "SHA, blob e trecho anterior",
  "after_evidence": "SHA, blob e trecho posterior",
  "motivations": [{
    "kind": "explicit_documentation",
    "source": "Identificador e endereço da evidência",
    "excerpt": "Trecho literal",
    "justification": "Por que o trecho fundamenta a classificação"
  }]
}
```

Os demais estados de revisão são `modified`, `removed`, `inconclusive`, `rejected` e `excluded`. Quando o detector não sugere um padrão, informe-o manualmente. Para uma candidatura sem caminho no artefato, forneça `entity_path`. A confirmação de um item excluído exige `exclusion_override`. Revisores usam IDs distintos. Divergências ficam registradas; a resolução exige um registro de consenso explícito, com `"consensus": true`, após pelo menos duas revisões independentes. Os arquivos de entrada dos revisores permanecem sob controle deles e os resultados são publicados sem sobrescrita. Decisões de exemplo são sintéticas.

## RQ1, RQ2 e RQ3

- **RQ1** separa o evento observado dos rótulos atribuídos na revisão. Liga SHA, mensagem, data, arquivos, componente, blobs, evidências, PRs quando coletados e manifesto. Os totais de `summary.json` contam registros revisados e não deduplicam introduções conceituais entre arquivos.
- **RQ2** acompanha a entidade em alterações pela cadeia de primeiros pais. Para renomeações, informe o caminho conhecido no fim com `--end-path`. O JSON de observações mapeia SHA para um objeto com `state` (`present`, `absent` ou `unavailable`), `reviewer`, `justification` e `evidence` obrigatória em decisões conclusivas. Revisões sem avaliação permanecem indisponíveis. O manifesto identifica as avaliações fornecidas que ficaram fora da trajetória observada. A primeira ausência confirmada delimita um intervalo com a última presença; uma ausência posterior jamais fornece por si só a data exata de remoção. Sem ausência confirmada, a censura ocorre na última presença confirmada. Durações usam datetimes dos commits apenas quando sua ordem é coerente. Não são calculadas médias de permanência. Permanência observada não comprova validade arquitetural.
- **RQ3** reúne mensagens, descrições de PRs, discussões, issues, comentários e revisão de código. O intervalo de abertura de issues usa `created_at` e por padrão vai de dois meses de calendário UTC antes do commit até o instante do commit, excluindo esse instante. Se o dia não existir no mês inicial, usa o último dia disponível. Essa escolha está pendente de aprovação metodológica. `--days` usa duração fixa, com efeito diferente em meses desiguais. A codificação humana distingue `explicit_documentation`, `related_reference`, `temporal_association`, `researcher_interpretation` e `insufficient_evidence`. Evidências de referência e tempo não estabelecem motivação.

Os artefatos ficam separados em `snapshots.json`, `candidates.json`, `manifest.json`, `reviews.json`, `confirmed.json`, `rq1.json`, `rq2-observations.json`, `rq3-evidence.json`, `rq3-coding.json`, `exclusions.json` e `summary.json`, conforme as fases executadas. O manifesto conserva estados completos e parciais. O conteúdo histórico pode conter código proprietário, segredos e dados pessoais. Os pesquisadores respondem pela seleção ética, verificação da licença, minimização, acesso, retenção e revisão das evidências antes de compartilhá-las. Nenhuma coleta empírica é executada pelo modo sintético.

Cada arquivo é publicado separadamente. Se uma fase terminar depois de publicar apenas parte dos artefatos, preserve os arquivos já produzidos e execute a fase em outro diretório.
