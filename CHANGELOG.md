# Histórico de mudanças

## 0.1.0

Primeiro MVP local da MineFlow, preparado para distribuição por wheel e sdist.

### Adicionado

- API extensível de coleta por recurso e em lote, com resultados e manifestos de execução.
- Provedor Git local de leitura e coletor de commits, com revisão fixada e suporte a repositórios comuns, bare, worktrees, shallow e objetos SHA-1 e SHA-256.
- Filtros declarativos compostos, predicados personalizados e projeção de campos.
- Enriquecimento sob demanda com patch, arquivos modificados e conteúdo histórico verificado, com limites e resultados parciais explícitos.
- Exportadores JSON e CSV, manifesto independente e representação reversível de caminhos não UTF-8.
- Publicação por arquivo com temporários, proteção contra sobrescrita por padrão e modo CSV de planilha.
- Guias técnicos, exemplos e arquivos de teste no sdist.

### Corrigido durante a consolidação

- Rejeição de caminhos que terminam em um componente de diretório antes da normalização.
- Rejeição de campos de registros fora da projeção declarada no CSV, evitando perda silenciosa.
- Preservação de exceções inesperadas de implementações de caminhos.
- Proteção textual uniforme no CSV de planilha, inclusive para datas, UUIDs e estados codificados como texto.
