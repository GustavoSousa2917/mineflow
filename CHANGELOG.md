# Histórico de mudanças

## 1.0.0

- Consolidação da API pública e da documentação de instalação, integração e limites.
- Auditoria acadêmica com evidências rastreáveis, métricas reproduzíveis e roteiro de apresentação offline.
- Validação do wheel e do sdist em ambientes limpos e verificação das seis demonstrações sintéticas.

## 0.4.0

- Cinco aplicações consumidoras para commits, churn, issues, releases e rastreabilidade.
- Aplicação científica independente com triagem estática de Observer em Python, revisão humana, evidências documentais e observações longitudinais.
- Demonstração offline reproduzível, guias de execução e matriz de componentes reutilizados.
- Distribuição fonte com aplicações e testes. O wheel continua restrito à biblioteca.

## 0.3.0

- Configuração direta de provedores oficiais com `Miner.from_git` e `Miner.from_github`.
- Coleta de endpoints GitHub GET autorizados com respostas em objetos ou listas e projeção local.
- Evidências de associação commit–PR, referências textuais, intervalos temporais e composição exportável com manifestos de origem.
- Histórico Git por primeiros pais, rastreamento de caminhos e observações longitudinais definidas pelo consumidor.
- Guias técnicos e exemplo integrado offline de Git local e GitHub.

## 0.2.0

- Cliente JSON HTTPS somente leitura, com origem fixa, transporte injetável, limites e retries.
- Integração GitHub REST versionada com nove recursos de coleta e distinção entre discussões de issues, discussões de PRs e comentários de revisão.
- Sessões com parâmetros validados, SHA fixado para commits, proveniência de páginas e falhas explícitas.
- Enriquecimento por arquivos modificados e fragmentos de patch marcados quanto à disponibilidade e às limitações de completude.
- Exportação local preservada, com metadados opcionais da fonte remota.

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
