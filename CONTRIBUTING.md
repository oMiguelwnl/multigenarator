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

- `action`: `merge`, `sync` ou `delete`; para merge ou exclusão, `source` e `target`
  são nomes locais curtos, distintos;
  `target` é `develop` ou `main`. `head` e `base`: hashes completos atuais respectivamente.
- `tree`: hash da árvore do resultado revisado, não do commit. Para avanço rápido,
  usar a árvore da ponta; para exclusão, a do destino já integrado. Não aprovar conflitos
  ainda não resolvidos. Não executar o merge para descobrir se está autorizado.
- `required`: lista completa de IDs do plano original; `tasks` e `evidence`: mapas com
  exatamente os mesmos IDs, respectivamente valor `PASS` e referência verificável ao
  resultado de cada tarefa. `blockers`: lista vazia; `verdict`: `PASS`.
- `author` e `reviewer`: pessoas distintas; `approval`: referência à autorização explícita
  para esta operação. Retirar o registro após uso. Não reaproveitar para outra operação.
- Para `sync`, use `source: origin/develop` (ou `origin/main` para `main`). Revise
  todo o intervalo entre `base` (ponta local) e `head` (ponta recém-buscada do
  remoto), e use a árvore de `head`. Só é aceito avanço rápido para esse SHA
  exato, com o mesmo aceite e a mesma restrição de ancestralidade do Roadmap.
  Execute `git merge --ff-only <SHA-revisado>` na worktree limpa do destino.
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

Os hooks `commit-msg` e `reference-transaction` são instalados juntos no diretório
Git comum, não em um checkout que pode mudar ou desaparecer. A configuração local
vale para todas as worktrees do clone. Revise a origem dos dois scripts e o caminho
efetivo em cada worktree. Se existirem outros hooks, preserve-os antes de prosseguir.
Use somente um commit de confiança, nunca o código não revisado de um PR.

Instalação em outro clone, na raiz do repositório, em Bash. Defina
`REVIEWED_COMMIT` com o SHA completo e confiável aprovado na revisão:

```bash
(
set -euo pipefail
git config --show-origin --get-all core.hooksPath || true
[[ "${REVIEWED_COMMIT:?informe o SHA completo revisado}" =~ ^[0-9a-f]{40}$ ]]
rev=$(git --no-replace-objects rev-parse --verify "$REVIEWED_COMMIT^{commit}")
[[ "$rev" == "$REVIEWED_COMMIT" ]]
snapshot=$(mktemp -d)
trap 'rm -rf -- "$snapshot"' EXIT
objects=$(git rev-parse --path-format=absolute --git-path objects)
mkdir "$snapshot/tree"
# Use a fresh Git directory so local archive attributes cannot omit tests.
env -i PATH="$PATH" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
  git init --quiet --bare --template= "$snapshot/repo.git"
env -i PATH="$PATH" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
  GIT_ATTR_NOSYSTEM=1 GIT_OBJECT_DIRECTORY="$objects" \
  git --no-replace-objects --git-dir="$snapshot/repo.git" \
  -c core.attributesFile=/dev/null archive --format=tar "$rev" |
  env -i PATH="$PATH" tar -xf - -C "$snapshot/tree"
mkdir "$snapshot/home"
(cd "$snapshot/tree" && env -i PATH="$PATH" HOME="$snapshot/home" \
  GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
  python3 -E -s -B -m unittest discover -s tests/tooling -v)
common=$(git rev-parse --path-format=absolute --git-common-dir)
dest="$common/shared-hooks-$rev"
mkdir -m 700 "$dest"
git config --local --get core.hooksPath >"$dest/previous-path" || true
for hook in commit-msg reference-transaction; do
  git --no-replace-objects show "$rev:.githooks/$hook" >"$dest/$hook"
  cmp "$dest/$hook" "$snapshot/tree/.githooks/$hook"
  chmod 700 "$dest/$hook"
done
git config --local core.hooksPath "$dest"
git config --show-origin --get core.hooksPath
)
```

Para reverter, confira o caminho salvo em `previous-path` e restaure o valor
local anterior; se não existia, remova apenas a chave local. Atualizar o checkout
não altera os scripts instalados. Se mover o clone, atualize o caminho absoluto.
Configuração específica de worktree pode sobrepor a configuração
local; confira `git config --show-origin --get core.hooksPath` em caso de dúvida.
Hooks locais não são transferidos automaticamente pelo clone, não validam
commits antigos recebidos por fetch e não controlam commits feitos pela interface
do GitHub. O workflow `.github/workflows/conventional-commits.yml` valida títulos de PRs e
novos commits destinados a `main` e `develop`. As proteções remotas exigem
PR e o check `Conventional Commits`, sem force-push nem exclusão de branch.
Não se exige aprovação de outra pessoa (repositório individual); discussões
devem estar resolvidas e a base atualizada antes do merge.

No push para `feature/branch-completion`, `Branch completion` testa os hooks do
commit publicado e verifica a ancestralidade em relação ao Roadmap 4. Nos PRs
para `main` e `develop`, o checkout do job aponta para a base e a ponta do PR é
inspecionada como objetos Git. Os testes do PR não validam os hooks novos do
candidato: no primeiro PR, a própria base ainda não contém esses testes.
Registre separadamente os resultados no SHA exato do candidato.

O YAML do workflow vem do merge do PR no evento `pull_request`, mesmo quando
o checkout aponta para a base. Revise alterações ao workflow como parte do PR.
Não trate o resultado como verificação independente do candidato; antes de
torná-lo obrigatório com essa finalidade, use uma política controlada fora do
diff do PR. O workflow não é obrigatório por padrão, não envia `completion.json`
e não substitui o aceite humano. Histórico do Roadmap ausente ou compartilhado
fora da base bloqueia a verificação de ancestralidade.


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
