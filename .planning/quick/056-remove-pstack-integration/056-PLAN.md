# Quick Task 056: Remover PStack do projeto

## Objetivo

Remover a integração PStack do projeto — marketplace, submódulo, perfis/configurações e documentação — preservando configurações sem relação com PStack. Não excluir o repositório upstream nem outras branches.

## Contexto e restrições

- A integração existe em `origin/develop`, não em `origin/main`. Após a aprovação deste plano e antes das alterações de código/configuração, avançar a branch limpa desta tarefa para `origin/develop`; manter este plano.
- Alterar apenas as sete superfícies listadas nas tarefas. Não tocar no runtime Python, em cópias locais do PStack, em outras branches ou nas configurações de Codex/Playwright não relacionadas.
- Em `.codex/config.toml`, remover somente as seis linhas de roteamento de modelos PStack e preservar o bloco MCP do Playwright.
- Trabalho exclusivamente de configuração e documentação; não exige prova de UI. Testes da aplicação não são proporcionais a esta alteração; validar estruturalmente com diff, `git diff --check` e busca de referências.

## Tarefas

### 1. Remover o registro e o submódulo PStack

<action>
Remover somente o registro PStack de `.agents/plugins/marketplace.json`, sua seção de `.gitmodules` e o gitlink do submódulo `.agents/plugins/pstack-openai`. Não apagar ou alterar o repositório upstream.
</action>

<files>
- `.agents/plugins/marketplace.json`
- `.gitmodules`
- `.agents/plugins/pstack-openai` (gitlink de submódulo)
</files>

<verify>
```powershell
git diff HEAD --check
git diff HEAD -- .agents/plugins/marketplace.json .gitmodules .agents/plugins/pstack-openai
git diff HEAD --name-status -- .agents/plugins/pstack-openai
```
Inspecionar o diff para confirmar que somente a entrada PStack foi removida do marketplace, a configuração do submódulo desapareceu e a mudança de status do gitlink é `D`. O `git diff` compara com HEAD sem depender de alterações no index.
</verify>

### 2. Remover perfis e roteamento PStack do Codex

<action>
Excluir os dois perfis de agente exclusivos do PStack e retirar apenas as seis linhas de roteamento PStack de `.codex/config.toml`; manter intacta a configuração MCP do Playwright.
</action>

<files>
- `.codex/agents/pstack-implementor.toml`
- `.codex/agents/pstack-researcher.toml`
- `.codex/config.toml`
</files>

<verify>
```powershell
git diff HEAD --check
git diff HEAD -- .codex/agents/pstack-implementor.toml .codex/agents/pstack-researcher.toml .codex/config.toml
```
Inspecionar o diff para confirmar a exclusão dos dois perfis, a remoção somente das seis linhas de roteamento PStack e a preservação do bloco MCP do Playwright.
</verify>

### 3. Remover instruções PStack da documentação e verificar o escopo

<action>
Remover de `AGENTS.md` a seção de roteamento PStack e a frase específica de inicialização do submódulo. Revisar o diff completo e confirmar que nenhuma referência PStack restante está em arquivos de projeto fora de `.planning/`; não alterar registros históricos de planejamento.
</action>

<files>
- `AGENTS.md`
</files>

<verify>
```powershell
git diff HEAD --check
git diff HEAD -- AGENTS.md
$pstackResults = git grep -n -i pstack -- . ':!.planning/**'
if ($LASTEXITCODE -eq 1) { Write-Output 'No PStack references outside .planning'; exit 0 }
if ($LASTEXITCODE -eq 0) { $pstackResults; exit 1 }
exit $LASTEXITCODE
```
Confirmar que o diff remove apenas a seção e a frase PStack indicadas. A busca deve terminar com `No PStack references outside .planning`.
</verify>
