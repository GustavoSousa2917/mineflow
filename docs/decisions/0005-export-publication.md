# ADR 0005 — Serialização versionada e publicação por arquivo

## Estado

Aceita e implementada na Etapa 7.

## Decisão

Expor exportação somente no resultado materializado. `Exporter` define uma estratégia intercambiável de escrita em fluxo de texto. O publicador administra a preparação e o ciclo de vida dos arquivos. JSON e CSV compartilham uma gramática para valores, inclusive envelopes reversíveis para caminhos com `surrogateescape` e mapeamentos com marcadores reservados. JSON inclui manifesto por padrão, e CSV publica manifesto auxiliar.

No modo sem sobrescrita, publicar por hard link evita a corrida entre pré-verificação e criação. Para sobrescrita explícita, usar substituição atômica da entrada final. Preparar todas as saídas antes da primeira publicação e publicar o arquivo principal primeiro.

## Alternativas consideradas

Transformar objetos desconhecidos em texto perderia tipos. Escapar surrogates isolados produziria strings que alguns leitores rejeitam. Gravar diretamente no destino poderia truncar arquivos anteriores após falha. Uma transação entre arquivos exigiria outro mecanismo de publicação.

## Consequências

O esquema tem versão própria. O CSV usa tokens JSON para distinguir ausência, nulo e tipo. O modo padrão de planilha acrescenta indicadores de texto, e o modo de intercâmbio entrega os tokens sem esse prefixo. A atomicidade vale por arquivo em um diretório confiável.
