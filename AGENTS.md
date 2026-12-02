# Instruções para desenvolvimento da MineFlow

- Preserve o arquivo LICENSE. Use inglês para código e identificadores e português brasileiro para explicações e documentação técnica interna.
- Mantenha o pacote em `src/mineflow/` e a compatibilidade com Python 3.10 ou superior. Use `mineflow.__version__` como fonte da versão do pacote.
- Verifique a branch e as mudanças locais antes de editar. Preserve alterações alheias à tarefa. Faça commit, push ou merge somente com autorização explícita.
- Mantenha o núcleo independente de provedores e aplicações consumidoras. Prefira composição, injeção de dependências e contratos pequenos nos pontos em que houver comportamentos alternativos reais.
- Priorize a biblioteca padrão. Adicione dependências somente quando houver necessidade demonstrável. Defina a API pública de forma explícita e implemente apenas o escopo aprovado.
- Mantenha credenciais fora do código, dos logs, dos manifestos e do histórico do Git. Use dados sintéticos ou repositórios temporários em testes. Guarde saídas locais de mineração em `results/`.
- Na aplicação científica consumidora, trate o prefixo de mensagem como sinal de candidatura. Exija evidência para confirmar padrões e motivações e examine a continuidade do padrão antes de classificá-lo como removido.
- Documente mudanças de escopo, contratos e decisões em `docs/`. Diferencie implementação disponível de planejamento e relate somente verificações executadas.
- Instale o extra `dev` em `.venv` e execute `python -m pytest`, `python -m ruff check .` e `python -m ruff format --check .` com o interpretador do ambiente virtual.
