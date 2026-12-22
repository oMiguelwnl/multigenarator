# Quick 057 — Aprovação de conclusão local

Base d077833, isolada do Roadmap. Contexto iniciado com `gsdd.mjs control-map`.
1. Exercitar referências reais num repositório temporário antes da implementação.
2. Bloquear alterações sem aprovação específica em main/develop e exclusão sem integração,
   separar revisão de tarefas, autorização e descarte de arquivos. Não executar merge ou limpeza.
3. Verificar alterações de base, dependência do Roadmap, aprovação obsoleta e regressões dos hooks.
4. Documentar limites locais, operação e resultados. Não mudar GitHub nem assinar aceites.

## Resultado local

`python3 -B -m unittest discover -s tests/tooling -v`: 15 testes iniciais passaram em
repositórios descartáveis após reproduzir os vetos ausentes. O teste de mensagens
agora usa feature para não depender de commits diretos em main. A política de
mensagens não mudou. Revisão e ativação compartilhada são etapas separadas.
Para TLC, comparar `required` com o plano aprovado e `evidence` com provas,
verificação independente e aceite do mesmo candidato. FAIL ou cobertura parcial bloqueia.
Revisão adicional: isolar ambiente Git e rejeitar operação protegida que também
mova outra branch na mesma transação. Dois testes de regressão adicionados.

## Ativação e CI — 2026-12-21

Após revisão independente, os dois hooks de `9b713a6` foram instalados no
diretório Git comum. Nas 12 worktrees, mensagens válidas passaram, mensagens
inválidas e atualizações simuladas de `develop` sem autorização foram rejeitadas.
Com a CI, os 18 testes locais passaram, incluindo os casos de histórico ausente,
candidato independente e ancestralidade não liberada. A autorização adicional
abrange apenas publicar `feature/branch-completion`, sem PR, merge ou mudança
nas proteções remotas. A execução remota é verificada separadamente pelo SHA.