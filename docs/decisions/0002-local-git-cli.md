# ADR 0002 — Git CLI para repositórios locais

## Estado

Aceita e implementada na Etapa 3.

## Contexto

A MineFlow precisa ler o histórico de repositórios Git locais, incluindo bare, worktrees e shallow. A versão inicial prioriza poucas dependências Python e precisa vincular a coleta à revisão registrada no manifesto.

## Decisão

- Usar o Git CLI via `subprocess`. A resolução verifica o repositório e converte a referência em um identificador completo. A travessia recebe exclusivamente o identificador resolvido.
- Usar `rev-list --topo-order` para a travessia e `cat-file --batch` para ler objetos enquadrados pelo tamanho em bytes. Assim, quebras de linha e caracteres de controle nas mensagens permanecem dados do objeto, e pais declarados na fronteira shallow são preservados.
- Limitar cada processo por timeout. Isolar variáveis herdadas de Git e configurações de usuário e sistema. Desabilitar acesso a protocolos remotos, busca preguiçosa, objetos substitutos, grafts e travas opcionais no subprocesso. Descartar o stderr e reportar falhas operacionais por classe.
- Introduzir o protocolo opcional `ContextProvider` para transportar limitações conhecidas com a revisão. O contrato original `Provider.resolve` permanece disponível para os provedores existentes.

## Alternativas consideradas

GitPython e PyDriller adicionariam dependências Python para operações já oferecidas pelo Git. A leitura direta de arquivos internos exigiria implementar detalhes de formatos, compressão, referências e worktrees que o Git já resolve. Um formato textual baseado em linhas ou delimitadores de mensagem e a revisão simbólica durante a coleta reduziriam a confiabilidade da leitura e da rastreabilidade.

## Consequências

O adaptador requer Git no `PATH`, com Git 2.45 ou superior como ambiente de referência. A coleta materializa a saída binária do lote e os resultados, e o timeout vale por comando. O SHA fixado assegura o ponto de partida enquanto seus objetos permanecerem disponíveis. O conjunto de ancestrais também depende da disponibilidade local e da fronteira shallow no momento da leitura.

- [Referência do Git e variáveis de ambiente](https://git-scm.com/docs/git/2.45.0)
- [Protocolo de leitura em lote](https://git-scm.com/docs/git-cat-file)
- [Ordem topológica do histórico](https://git-scm.com/docs/git-rev-list)
