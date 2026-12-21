# Contribuir com o Multilang

Consulte o [fluxo Gitflow com worktrees](docs/gitflow-worktrees.md).

- `main`: base estável escolhida a partir da Monarch local.
- `develop`: integração de melhorias concluídas.
- `feature/*`: trabalho isolado, um worktree por tarefa.
- `release/*`: estabilização; integrar em main e develop.
- `hotfix/*`: correção de produção; integrar em main e develop.

A feature `feature/roadmap-4-0-native-architecture` continua em execução e
permanece separada das branches permanentes. A Monarch legada é preservada.

## Conclusão antes de integrar ou excluir

Conferir a especificação, tarefas originais (incluindo subtarefas), critérios de aceite,
adiamentos explicitamente autorizados e resultados de regressão na base proposta.
Um teste verde, status limpo ou ancestralidade **não** substitui uma revisão independente
nem o pedido explícito do responsável. Não assinar pelo usuário. Revalidar a cada mudança.

O hook local `reference-transaction` recusa movimentação de `main` e `develop` sem
aceite, inclusive avanço rápido e commit direto. Aceita apenas avanço da base até a
ponta revista ou integração com exatamente esses dois pais e a árvore revista. Bloqueia
histórico novo compartilhado com Roadmap 4 local/origin até revisão da política.
Nunca excluir `main`, `develop`, `Monarch`, `safety/*` ou Roadmap 4.

O revisor mantém um único `completion.json` em `git rev-parse --git-common-dir`,
fora da árvore versionada. Não guardar credenciais. Antes de agir, conferir:

- `action`: `merge` ou `delete`; `source` e `target`: nomes locais curtos, distintos;
  `target` é `develop` ou `main`. `head` e `base`: hashes completos atuais respectivamente.
- `tree`: hash da árvore do resultado revisado, não do commit. Para avanço rápido,
  usar a árvore da ponta; para exclusão, a do destino já integrado. Não aprovar conflitos
  ainda não resolvidos. Não executar o merge para descobrir se está autorizado.
- `required`: lista completa de IDs do plano original; `tasks` e `evidence`: mapas com
  exatamente os mesmos IDs, respectivamente valor `PASS` e referência verificável ao
  resultado de cada tarefa. `blockers`: lista vazia; `verdict`: `PASS`.
- `author` e `reviewer`: pessoas distintas; `approval`: referência à autorização explícita
  para esta operação. Retirar o registro após uso. Não reaproveitar para outra operação.
- Exclusão exige novo aceite com `data_checked: true`, ponta já contida no destino e
  inspeção **antes** de remover a worktree: `git status --short -uall --ignored`, serviços,
  decks, caches úteis e backups. O hook não intercepta a remoção do diretório.

Limites: a verificação protege referências locais neste clone SHA-1, não operações no
GitHub ou em outro clone. Ela não autentica identidades, não lê provas externas nem
descobre tarefas omitidas também da lista original declarada. A revisão humana continua
obrigatória. Um veto de atualização pode ocorrer depois de o Git alterar o índice ou
arquivos; verificar o estado sem descartar mudanças. Não usar para substituir os PRs,
os checks remotos ou as proteções existentes. Manter os dois hooks executáveis juntos
em diretório confiável e estável e conferir `git config --show-origin --get core.hooksPath`.

## Mensagens de commit

Todos os novos commits, em todas as branches, seguem
[Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/).
O histórico anterior fica preservado; não reescreva commits antigos para adequá-los.

Formato: `tipo(escopo opcional)!: descrição`. Escopo e `!` são opcionais.
O projeto usa tipos e escopos em minúsculas; a descrição pode ser em português
ou inglês. Use uma descrição concreta e separe o corpo do título por linha vazia.

| Tipo | Uso |
|---|---|
| `feat` | Nova funcionalidade |
| `fix` | Correção de erro |
| `docs` | Documentação |
| `style` | Formatação do código, sem mudança de comportamento |
| `refactor` | Reorganização sem adicionar funcionalidade ou corrigir erro |
| `perf` | Melhoria de desempenho |
| `test` | Testes |
| `build` | Dependências e empacotamento |
| `ci` | Integração contínua |
| `chore` | Manutenção e integração de branches |
| `revert` | Reversão de mudança |

Exemplos:

```text
feat(vocabulary): adiciona validação de identidade lexical
fix(audio): impede reutilização de áudio incompatível
docs(gitflow): documenta worktrees
chore(merge): integra feature/minha-tarefa
revert: desfaz alteração no cache
feat(api)!: remove o endpoint legado
```

Uma quebra de compatibilidade exige `!` no título ou rodapé
`BREAKING CHANGE: descrição da quebra`. O hook verifica o formato do título
 e a separação do corpo; a revisão verifica o tipo correto e a descrição das
quebras. Não há geração automática de versões ou changelog nesta configuração.

Merges também seguem o padrão, sem a mensagem automática `Merge branch ...`:

```bash
git merge --no-ff feature/minha-tarefa -m "chore(merge): integra feature/minha-tarefa"
```

Use esse formato também no título de PRs, especialmente quando houver squash.
Para reversões, use `git revert --no-commit <commit>` e depois um commit com
`revert: ...`. Não use `--no-verify` para contornar o padrão. Commits temporários
`fixup!`/`squash!` não são aceitos pelo hook; use commits convencionais.

## Validação local em todos os worktrees

O hook `.githooks/commit-msg` usa apenas Python 3 e rejeita mensagens inválidas.
A instalação é por clone. Neste repositório, o caminho absoluto aponta para
`.worktrees/develop/.githooks`, de modo que também cobre branches antigas que
não possuem os arquivos do hook, sem editar seus arquivos ou commits.

Para instalar em outro clone, execute no checkout permanente de `develop`:

```bash
git config --show-origin --get core.hooksPath
# Se já houver hooks próprios, integre-os antes de substituir a configuração.
git config --local core.hooksPath "$(pwd)/.githooks"
python3 -m unittest discover -s tests/tooling -v
```

Mantenha esse checkout disponível. Se mover o clone ou o worktree, atualize o
caminho absoluto. Configuração específica de worktree pode sobrepor a configuração
local; confira `git config --show-origin --get core.hooksPath` em caso de dúvida.
Hooks locais não são transferidos automaticamente pelo clone, não validam
commits antigos recebidos por fetch e não controlam commits feitos pela interface
do GitHub. O workflow `.github/workflows/conventional-commits.yml` valida títulos de PRs e
novos commits destinados a `main` e `develop`. As proteções remotas exigem
PR e o check `Conventional Commits`, sem force-push nem exclusão de branch.
Não se exige aprovação de outra pessoa (repositório individual); discussões
devem estar resolvidas e a base atualizada antes do merge.


### Histórico anterior à adoção

O check remoto não exige reescrever o histórico já existente: commits alcançáveis
pelos snapshots `134fd47` (Roadmap 4 em andamento) e `3216a0e` (adoção local da
política) estão isentos. Os SHAs completos estão fixados no workflow. Novos commits
fora desses snapshots e todos os títulos de PR são validados. Não amplie essa
isenção para encobrir novos commits inválidos.

O workflow usa `pull_request_target` somente com permissão de leitura: executa
o validador da base confiável, busca objetos Git da feature e lê suas mensagens,
sem executar ou fazer checkout de código da feature. O mesmo check roda nos
pushes a `main`/`develop`. Merges no GitHub devem usar o título convencional do PR.
