# Melhoria da geração após o piloto Musgrave

Escopo de 22/12/2026 na feature/visual. Preservar os pacotes entregues, o esquema Anki, o léxico, as regras linguísticas especializadas e o padrão de uma gravação por vez.

1. **Qualidade e reparos.** No piloto, 11 dos 81 aprovados foram editados. Preservar os motivos da avaliação estruturada de sentido, classe e gramática até a correção. Testar contexto de reparo, cache e indisponibilidade.
2. **Alternativas.** Dos 21 reparos, dois recuperaram o item. Aproveitar a segunda frase da resposta dupla do Highlight DE sob as mesmas verificações. Validar também a alternativa de uma resposta de reparo. Limitar a uma nova geração e impedir que exemplos rejeitados cheguem à voz.
3. **Retomada.** Separar os 19 textos pendentes de falhas técnicas no Studio. Usar os totais finais da CLI, manter o trabalho original, limitar a retomada aos itens necessários e exigir escolha explícita para exportação parcial.
4. **Concorrência.** Com dois executores houve nove limitações em 170 tentativas. Reduzir a concorrência do trabalho quando o provedor limitar a voz, sem criar novas tentativas. Simular com e sem sobreposição e conferir ordenação, cache e mesma voz.
5. **Validação.** Executar testes offline de serviços, integração e painel. Em uma futura geração autorizada, comparar o mesmo conjunto de 100 formas e novos controles, com revisão independente. Medir edições entre aprovados, aproveitamento de alternativas, chamadas, tokens, retomadas, tempo até pacote válido e limitações por tentativa. Repetir o ensaio de 81 pares com cache frio antes de recomendar paralelismo por padrão.

Não integrar inventários externos ou substituir decisões de revisão por aprovação automática. O piloto original é uma referência e não uma garantia de ganho.

## Resultado da implementação

- Os diagnósticos estruturados e o cache mantêm as causas da rejeição. A resposta dupla em alemão passa pelo validador tanto no lote quanto na regeneração individual. A alternativa ainda pode exigir uma consulta de avaliação, mesmo quando evita uma geração.
- O Studio diferencia revisão pendente de falha e mostra o aproveitamento das alternativas. A retomada usa o mesmo trabalho. Quando a verificação de uma lista ou frequência falha por indisponibilidade, o texto com tradução válida é reapresentado ao verificador.
- A janela paralela reduz a concorrência para uma gravação por vez até o final da execução de áudio ao observar limitação. O padrão continua sequencial. A síntese não ganha tentativas extras.
- Verificação offline com 412 testes Python selecionados, 32 testes do frontend, duas jornadas Chromium com serviços simulados, Ruff e compilação TypeScript/Vite. O Vite avisou que o JavaScript principal passou de 500 kB. A suíte global e a próxima medição com provedores reais continuam separadas desta verificação.

## Experimento após 292c6d9

Base 292c6d958b5f4be5cc646a5f9a151a0c528d0e29. Escopo restrito ao Highlight DE de vocabulário. Aceitar uma mudança de padrão somente se houver maior entrega correta sem aumento de custo por correto, ou economia de pelo menos 10% sem perda de entrega. Nenhum aumento de falsos aceites. Verificar revisão independente e intervalos pareados antes da decisão.

Com PYTHONPATH=src, usar scripts/benchmark_highlight_quality.py prepare comparacao.csv lexical-index.json pasta-nova. A triagem tem 23 pendentes e 17 controles. A reserva contém palavras externas ao piloto original, do mesmo léxico, sem comprovação de ineditismo em gerações históricas. Revisar definição e IPA antes de marcar revisada=1 em uma cópia da reserva. Preservar o original.

O executor scripts/run_highlight_trial.py recebe o CSV e uma pasta nova. A usa os padrões, B usa --prompt previous e C usa --prompt compact. D acrescenta --targeted à melhor variante. E compara a mesma variante com --skip-secondary. F usa --previous-judge. Para isolar o juiz ou o reparo, comparar somente entradas idênticas de cada etapa. A execução integral inclui variação de geração. Não interpretar diferenças entre frases distintas como efeito isolado do juiz.

Execução paga apenas com autorização explícita. Exige --authorized-live, --prices com preços verificados de entrada e saída por milhão e --remaining-usd com o saldo da fase. Deduzir gastos e reservas pendentes entre execuções, nunca executar em paralelo. A reserva local por chamada é uma estimativa, não um bloqueio da fatura pelo provedor. Tetos propostos de US$ 0,05 para a triagem e US$ 0,10 para confirmação. Sem Azure, Tatoeba ou exportação. Alternar ordem em três pares completos e confirmar separadamente na reserva.

Usar benchmark_highlight_quality.py pair pasta-nova controle/results.jsonl candidato/results.jsonl com pares sucessivos. Entregar apenas revisao-cega.csv ao revisor independente, com 1 para correto e 0 para incorreto em cada critério. Usar score comparacao.csv revisao-cega.csv --costs custo-controle custo-candidato. Não aprovar dados incompletos.

Verificação local com python -m pytest nos módulos test_highlight_experiments, test_generate_text_items, test_regenerate_text_item, test_highlight_reliability, test_definition_consistency, test_studio_productions, test_highlight_generation_audio_flow, test_provider_text_adapters, test_text_generation, test_text_validation, test_generate_audio_items, test_korean_text_generation e test_japanese_highlight_export. Foram 292 aprovações. Ruff passou. O preparo local reproduziu 11 e 17 divergências de forma e 180 exemplos únicos. Pendentes as chamadas reais, a revisão independente, a confirmação estatística e a suíte geral.

## Etapas 1–6 após a auditoria de 458 exemplos

Base c7e6320, escopo Highlight DE de vocabulário. Critérios de aceite offline — impedir os 21 exemplos negativos de chegar ao juiz, preservar os 21 contrastes positivos para avaliação, testar construções ambíguas e não alterar outros idiomas. Sem chamadas reais ou promoção do prompt compacto.

- Contrastes editoriais em tests/services/de_highlight_pairs.json. Não constituem revisão linguística independente.
- Correções pontuais de glosas com proveniência para versetzen e ausstrecken. Bloqueio da acepção incompatível de allem na ingestão de novos trabalhos. O índice original e os trabalhos anteriores permanecem intactos.
- Verificações conservadoras de acepção, classe e gramática em german_study.py. A escolha da segunda frase usa a mesma checagem. Orientações de flexão e regência no pedido inicial e no reparo, sem substituir palavras no texto gerado. Cache da frase de estudo v7 e política de validação v4.
- Comando de validação a partir da raiz com PYTHONPATH=src e conexões desligadas
  python -m pytest -q --tb=short tests/services/test_de_highlight_quality.py tests/services/test_highlight_experiments.py tests/services/test_generate_text_items.py tests/services/test_regenerate_text_item.py tests/services/test_highlight_reliability.py tests/services/test_definition_consistency.py tests/services/test_studio_productions.py tests/integration/test_highlight_generation_audio_flow.py tests/services/test_provider_text_adapters.py tests/services/test_text_generation.py tests/services/test_text_validation.py tests/services/test_generate_audio_items.py tests/services/test_korean_text_generation.py tests/services/test_japanese_highlight_export.py tests/services/test_lexical_grounding.py tests/services/test_highlight_ingest_lexical_items.py tests/services/test_studio_sources.py tests/services/test_studio_integration.py tests/services/test_highlight_vocabulary.py
- 439 testes aprovados e Ruff limpo nos sete arquivos Python alterados. Reaplicação local da forma exata e das novas regras nos 458 conjuntos de desenvolvimento, sem juiz ou ingestão. Foram sinalizados 64 por forma, 26 por gramática, 23 por sentido e um por classe. Dos 137 para correção, 114 sinalizados e 23 sem sinalização. Dos 47 antes aceitos com erro, 34 sinalizados. Nenhum dos 284 aptos e 37 incertos foi sinalizado. Evidência local em output/reports/musgrave-292c6d9/texto-real/auditoria/replay-local.csv.
- Pendentes validação inédita, revisão independente, comparação de provedores e suíte global. Não extrapolar taxa de acerto, custo ou recuperação. As verificações locais não substituem o julgamento de construções fora das regras.

## Após etapas 7 e 8 · validação local v5

Base 6f61f32. Highlight de vocabulário alemão. Critérios de aceite — identificar contrastes de classe e caixa, caso, regência do infinitivo com zu e sentidos auditados sem rejeitar os controles válidos. Preservar avaliação remota em caso de dúvida. Normalizar espaços na saída gerada sem mudar a caixa. Usar o mesmo lema na seleção da alternativa e na validação final. Cache de frase v8. Não trocar de modelo nem chamar provedores.

Executado o mesmo comando pytest de 19 módulos da seção anterior, com 461 aprovações em 29,55 s, e Ruff nos seis arquivos Python. Conferência offline da ocorrência única e de study_issue com lema do piloto ou reserva. Na amostra histórica de 458, 115 dos 137 para corrigir foram sinalizados e nenhum dos 284 aptos ou 37 incertos. Entre os 171 aceitos das etapas 7 e 8, foram sinalizados 10 dos 14 alertas e nenhum dos demais. Evidências locais em output/reports/musgrave-292c6d9/etapas-7-8/replay-historico-v5.csv e replay-novo-v5.csv.

As regras são heurísticas de escopo limitado. Não foi instalado modelo sintático. Untereinander, lauschte, Räume e ward permanecem para avaliação contextual. Essas amostras foram usadas para desenvolver as regras. Falta medir generalização em outro conjunto independente e executar a suíte global.

## 23/12 · Sintaxe opcional no Highlight de vocabulário DE

Base 4f5c4f3. Objetivo — vincular o alvo por posição e usar classe, núcleo e dependentes antes do juiz remoto. Critérios de aceite — sinalizar os quatro alertas restantes, preservar os controles positivos, reutilizar o modelo sem downloads na geração e manter o fluxo anterior quando indisponível. Sem novo provedor, chamadas pagas ou alteração de decks.

- Ambiente Windows local verificado com Stanza 1.11.0 e torch 2.8.0 CPU. PyTorch 2.16.0 recusou o formato antigo dos pesos. Stanza 1.15.1 não carregou as dimensões do parser. Não desativar a proteção de leitura de pesos. O perfil verificado foi preparado com python -m multilang.cli native vocabulary prepare-model de --syntax. Dependências opcionais e modelos são locais, fora do Git. Nenhum download implícito.
- Executar o comando de 19 módulos acima com tests/services/test_language_models.py tests/services/test_language_model_profiles.py tests/cli/test_model_profile_commands.py adicionais. Resultado em 56,74 s — 503 passaram e 2 testes de links simbólicos de test_language_models.py falharam na montagem do cenário com WinError 1314. Ruff passou nos sete arquivos Python. A suíte global com python -m pytest -q --tb=short --disable-warnings parou em quatro erros de coleta por falta de resource e fcntl no Windows.
- Em output/reports/musgrave-292c6d9/etapas-7-8, replay-novo-v6.csv e replay-historico-v6.csv com o Stanza real. Carga de 13,03 s, passagens de 8,84 s e 17,89 s. Sinalizados 14 dos 14 alertas conhecidos entre 171 aprovações, incluindo uma incerteza. Histórico com 115 dos 137 a corrigir e nenhum dos 284 aptos ou 37 incertos. Em contrastes-v6.csv, seis alertas e seis controles de encaminhamento ao juiz como esperado. Evidência de desenvolvimento, sem estimativa de precisão independente. Faltam revisão independente e execução global em ambiente compatível. Sem merge.

## Consolidação de 28/12/2026 · base d0527dc

Escopo offline. Verificar contrastes de sentido em alemão, preservar IPA lexical e sinalizar fontes automáticas isoladas ou divergentes. Manter a seleção explícita por catálogo e preservar o identificador openrouter/free ao passar por LiteLLM. Separar bloqueios POSIX na coleta do Windows e proteger caminhos de modelos contra junções.

- Windows Python 3.13.7, MULTILANG_STUDIO_CONNECTIONS_ENABLED=0. Comando pytest anterior acrescido de tests/services/test_language_models.py tests/services/test_language_model_profiles.py tests/cli/test_model_profile_commands.py tests/services/test_library_pronunciation_adapters.py tests/services/test_studio_connections.py. 538 passaram, 2 pulados. Após ajuste de roteamento e teste de conflito, python -m pytest -q --tb=short tests/services/test_studio_connections.py tests/services/test_library_pronunciation_adapters.py passou 30. python -m pytest --collect-only -q coletou 5177. Coleta não comprova aprovação global.
- WSL Ubuntu Python 3.14. python3 -m pytest -q --tb=short tests/services/test_language_models.py tests/performance/test_native_scale.py tests/services/test_korean_grammar_audio.py tests/services/test_korean_official_context_review.py tests/services/test_korean_registry_context_review.py passou 146 antes do ajuste de importação para lint. No Windows os três módulos com flock são pulados e a medição Linux de RSS não roda.
- Ruff nos arquivos alterados passou. npm --prefix frontend test passou 33. npm --prefix frontend run build passou com alerta de tamanho. Sem chamadas reais de geração ou autenticação.
- Evidência local em de100-v6/consolidacao. 137 exemplos embaralhados, triagem provisória de 37 edições (6 correções prováveis, 4 incertas, 27 editoriais) e 63 controles. IPA de 100 formas, 11 com variantes lexicais, 1 coincidência literal com gruut. Diferenças de convenção não provam erro. A exigência de confirmação pode aumentar a revisão em todos os fluxos alemães que usam o adaptador.
- Pendências de aceite: revisão independente de sentido e IPA, amostra reservada, suíte global, confirmação do modelo na conta, validação real por idioma, áudio e importação após aprovação. Sem publicação ou integração.

## 28/12/2026 · Reutilização de conexão, base 893f7da

Escopo de generate e repair-text no Studio/CLI. Uma ponte por lote serial e diretório Codex. Manter login e catálogo por chamada, uma conversa efêmera por solicitação, encerrar no fim e descartar conexões com falha sem repetir requisição. A API do Gemini mantém o fluxo existente.

- Dois testes novos falharam antes da implementação. Windows, ambiente .venv-studio-win, PYTHONPATH=src, MULTILANG_STUDIO_CONNECTIONS_ENABLED=0.
  python -m pytest -q --tb=short tests/services/test_studio_connections.py tests/services/test_provider_text_adapters.py tests/cli/test_generate_command.py tests/cli/test_generate_webdav_highlights_command.py tests/services/test_generate_text_items.py tests/services/test_studio_productions.py
  141 passaram em 46,54 s. Ruff nos três arquivos Python alterados e git diff --check passaram.
- Medição isolada, python .multilang/stdio_bench.py com .multilang/stdio_fixture.py local substituindo o executável por Python sem rede. Uma sequência de 203 solicitações por configuração. Sem lote, 203 processos em 13,003 s, mediana 63,50 ms, p95 70,09 ms. Com lote, um processo em 0,191 s, mediana 0,60 ms, p95 0,96 ms. Esse teste mede transporte local simulado. Não estima o tempo real do Codex ou da inferência.
- Pendência de validação externa. Repetir a amostra com o mesmo modelo e parâmetros, comparar latência, erros, aprovações e tempo de inicialização. Comparador separado em output/reports/musgrave-292c6d9/de100-luna-batch/benchmark.py. Baseline de 949,74 s intacta. Não houve nova geração ou síntese. O catálogo do OpenRouter confirmou google/gemini-2.5-flash-lite, salvo como seleção local.

## 28/12/2026 · Highlight e compatibilidade, base a60ca55

Escopo e aceite. Distinguir partícula ligada ao verbo de artigo e preservar o lema separável esperado. Orientar infinitivos e comparativos sem mudar a expressão. Evitar usar IPA de outra forma em vocabulário alemão. Verificar caminhos comuns e idiomas especializados. Preservar hashes coreanos, leitura limitada e rejeição de links. Nenhuma nova geração paga ou alteração de provedor.

- Seis casos novos de regressão reproduzidos antes das mudanças. Testes de dependência com analisador simulado. O cache de frases mudou de v9 para v10 apenas na modalidade de forma de estudo. Sem alteração de concorrência. A avaliação local do lote inédito está em output/reports/musgrave-292c6d9/de100-v10/relatorio.md. Executado conferir.py com PYTHONPATH=src;scripts e provedores bloqueados.
- Windows 3.13, .venv-studio-win, UTF-8, PYTHONPATH=src;scripts e MULTILANG_STUDIO_CONNECTIONS_ENABLED=0. Repetir a linha de pytest que começa por tests/services/test_de_highlight_quality.py acima, com -rs e os seguintes arquivos adicionais em tests/services/test_*.py: library_pronunciation_adapters, studio_connections, language_models, korean_language_support, provider_response_cache, mandarin_language_support, mandarin_orthography, korean_text_quality, lexical_lookup, assemble_export_cards, korean_audio_runtime, korean_personal_audio, korean_grammar_course, kindle_highlight_parser. Incluir tests/cli/test_generate_command.py. Resultado final 721 passaram, 3 pulados por falta de privilégio de links simbólicos. Ruff e git diff --check passaram.
- Ubuntu WSL, PYTHONPATH=src:.multilang/linux-deps, python3 -m pytest -q --tb=short tests/services/test_korean_grammar_course.py tests/services/test_korean_grammar_audio.py tests/services/test_language_models.py. 52 passaram incluindo os três casos de links. As falhas iniciais apontaram conversão CRLF dos dados coreanos e O_NOFOLLOW indisponível no Windows. Mantidos os hashes, fixado LF nos dois arquivos e usada abertura sem seguir pontos de nova análise no Windows. As referências duplicadas de localidade usam a constante existente.
- Pendente validação independente, benchmark Gemini autorizado com medição de custo e paralelismo, validação real por idioma, suíte completa e avaliação de integração. Sem merge ou publicação.

## 30/12/2026 · Validação multilíngue, base ddbfba4

- [x] Voltar a frases completas no reparo. O commit `cc5eff0` acrescentou orientações de sujeito, regência e conjugação por idioma. O commit `ddbfba4` acrescentou a seleção de alternativas completas pelo mesmo validador e reaproveitou a rejeição de frases repetidas durante o reparo. Coreano e latim seguem seus fluxos especializados.
- [x] Reavaliar o histórico offline. Foram 1.516 registros, incluindo ocorrências repetidas, e 857 testes selecionados aprovados no Windows. O replay simulou parte dos analisadores e o juiz semântico. Os contrastes alemães conhecidos passaram, com 21 negativos retidos e 21 positivos encaminhados.
- [x] Validar texto com Gemini 2.5 Flash Lite. Foram 49 aprovações automáticas em 50 entradas de inglês, espanhol, francês, japonês e mandarim, com 104 chamadas, 34.346 tokens registrados, US$ 0,0044468 e 75,21 s. Uma alternativa em espanhol evitou nova geração. Em inglês, o sentido incorreto de `book` foi rejeitado.
- [x] Revisar os 50 pares salvos. Quarenta e oito frases atuais foram aceitas sem ressalva. Em `rivière`, a frase antiga ilustra melhor a definição. Em `book`, a frase antiga usa o sentido correto. Passaram também as 10 correspondências de alvo e leitura em japonês e as 10 verificações de escrita simplificada e presença textual do alvo em mandarim. O ensaio usou entradas conhecidas, e a revisão conhecia a origem de cada frase.
- [ ] Montar comparação pareada com as mesmas entradas, modelo, configuração e critérios, incluindo exemplos inéditos. Embaralhar as versões para revisão independente e medir correção de sentido, classe e gramática, recuperação após reparo, falsos aceites, chamadas, tokens, latência e custo por exemplo correto. Fazer chamadas reais após autorização específica.
- [ ] Validar separadamente os caminhos especializados de japonês, mandarim, coreano e latim conforme as alterações que os atingirem. Para um teste completo da dashboard, conferir tradução, persistência, áudio, exportação e importação em perfil Anki descartável. Executar a suíte completa antes da integração.

Evidências locais em `output/reports/multilingual-recovery-v14/`. A base offline está em `relatorio.md` e `replay.csv`. O ensaio real está em `validacao-real.md` e `gemini-5x10/`. A revisão está em `revisao-editorial.md` e `revisao-editorial.csv`. Esses arquivos gerados ficam na pasta de saídas local.

Os resultados demonstram a execução da estratégia em amostras pequenas. O ganho de qualidade, latência ou custo continua pendente de comparação controlada. Nenhum deck foi atualizado nesta etapa.
