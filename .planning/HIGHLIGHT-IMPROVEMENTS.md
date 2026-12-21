# Highlight DE — plano de implementação e validação

Referência Musgrave em 6a0d5f5. Preservar os artefatos originais em output/reports/musgrave-highlight-baseline e musgrave-recovery. Separar desempenho com cache e sem cache.

| Fase | Mudança | Evidência | Verificação e condição de adoção |
|---|---|---|---|
| 1 P0 | Sentido, classe e gramática | neben, bei, längs | Casos contrastivos, 300 pares com revisão independente, precisão proposta ≥98% |
| 1 P0 | Circuito, contrato e revalidação | 584 reparos duplamente bloqueados | Falha de esquema não dispara 403, sonda seguinte disponível, nenhuma regeneração por serviço indisponível |
| 1 P0 | Recuperação por causa | 413 frases recuperadas sem regenerar | Reinício idempotente, nenhum item aprovado sem validação |
| 1 P1 | Consumo por tentativa | 4.919 chamadas, 1.823.719 tokens, USD 0,2334763 nas capturas | Reconciliar eventos físicos, custos ausentes e p95 |
| 2 P1 | Estratégias de frase completa | 152 formas difíceis | Comparar uma, duas e alternativa sob demanda em 152 difíceis e 150 comuns |
| 2 P1 | Prévia lexical local | 83 bloqueios | Comparar com ingestão em três listas sem chamadas pagas na prévia |
| 2 P1 | Recuperação de mídia | 38 palavras ausentes | Só recuperar falhas transitórias, preservar 762 gravações boas |
| 2 P1 | Atualização explícita de notas | 399 GUIDs recuperados manualmente | Importação em perfil descartável, nenhuma colisão ou perda de revisão |
| 3 P2 | Dois executores de voz | 97,59% do áudio em TTS | Três repetições com caches equivalentes, ganho ≥20%, sem piora de qualidade ou falhas |
| 3 P2 | Sobrepor texto e voz | Espera mediana de 25 min | 500 e 1.000 itens, medir primeiro par, cancelamento e retomada |
| 3 P2 | Reduzir cópias e leituras repetidas | 29.350 consultas de áudio | Comparar SQL, RAM, latência e ordem sem perder confirmação individual |
| 4 P3 | Escala e capacidade | Sem saturação local comprovada | Simular 1k, 5k, 10k. Sem adquirir infraestrutura sem evidência |

Mudanças experimentais permanecem desligadas por padrão. Não usar a simulação como medição Azure. Antes de ativar, comparar vazão, p95/p99, custo, falhas, duplicação e integridade de todos os pares. Reverter a configuração em caso de regressão. Manter PostgreSQL, SDK Azure, cache verificado, contratos de outros idiomas, controle de exportação e modelo Anki. Chamadas reais e geração de decks dependem de autorização posterior.

## Operação e limites

- Para o vocabulário alemão no Gemini 2.5 Flash Lite via OpenRouter, MULTILANG_HIGHLIGHT_DE_CANDIDATES aceita single, dual (padrão) e on_repair. A última estratégia pede a segunda candidata apenas no reparo. A decisão estruturada exige sentido, classe e gramática consistentes. Uma resposta incerta fica pendente.
- Em trabalhos Highlight DE com Azure direto, MULTILANG_HIGHLIGHT_AUDIO_WORKERS aceita 1 (padrão) ou 2. MULTILANG_HIGHLIGHT_OVERLAP_AUDIO é falso por padrão. Há no máximo um par em andamento. A escrita no banco permanece na thread da execução. Testar uma configuração de cada vez.
- No Studio, após falha em Highlight DE, escolher entre correção, recuperação de mídia ausente, repetição de exportação ou pacote parcial dos aprovados. A tentativa automática adicional é limitada a um ciclo quando todas as falhas de áudio são bloqueios locais ou limitações de taxa identificadas. Erros de resultado desconhecido exigem avaliação.
- No comando export, --update-from-job ID_ANTERIOR seleciona explicitamente uma exportação anterior de vocabulário alemão no mesmo banco. Só combina item, lema, grafia e acepção compatíveis. Sem identificação de acepção em ambos os trabalhos exige definição idêntica. O restante mantém os identificadores do novo trabalho. Não apaga notas antigas. Testar primeiro em perfil Anki descartável. Um pacote avulso não substitui os snapshots do banco.

## Evidências offline de 21/12/2026

A prévia sobre as 1.281 entradas únicas encontrou 1.198 elegíveis no primeiro índice e 1.277 no índice suplementar. No último havia 1.276 grafias distintas. A prévia evita decidir automaticamente se grafias iguais têm o mesmo sentido.

Para repetir a simulação local na raiz com Python e os registros preservados, usar scripts/benchmark_highlight_replay.py com --text apontando para o JSONL de geração inicial, --audio para o JSONL da síntese recuperada e --usage para os JSONL de geração e recuperação, uma vez cada. A saída JSON apresenta 20 cenários. Não contém texto do usuário. Nesta execução as chamadas do modelo totalizaram 4.919, com 1.823.719 tokens e USD 0,2334763 registrados, sem incluir a fatura da Azure.

A simulação reutiliza amostras de duas etapas distintas e supõe todos os textos aprovados, sem contenção adicional nem nova limitação de taxa. Para 1.000 itens, estimou 3.505 s sequenciais e 1.827 s com duas sínteses e sobreposição. Esses números não habilitam o modo experimental por padrão.

Permanecem para validação com autorização de geração a precisão independente, o comportamento das APIs reais com as novas configurações, a fatura e a atualização em um perfil Anki descartável. Não houve edição retroativa dos cartões entregues.

## Extensão multilíngue — 21/12/2026

Esta seção atualiza o alcance das opções anteriores. Os números de Musgrave continuam específicos da lista alemã.

- O Studio mostra a cobertura local para listas e destaques com índice disponível, respeitando o idioma de apoio da lista. O coreano mantém seu fluxo de resolução morfológica e privacidade. Entradas elegíveis e formas distintas são contadas separadamente.
- Em frequência, listas e destaques, é possível retomar por áudio ou exportação após falha. A recuperação automática é limitada a uma passagem de mídia ausente quando todas as falhas foram por limite de taxa ou bloqueio local. Exportação parcial exige escolha explícita e só se aplica a listas e destaques fora do coreano.
- O verificador estruturado do Gemini 2.5 Flash Lite pelo OpenRouter separa sentido, classe e gramática nas modalidades que usam a verificação comum, exceto coreano e latim. As instruções alemãs, a seleção de frases alternativas e a exigência da forma exata continuam específicas.
- Para atualizações Anki, --update-from-job aceita listas e destaques em modo vocabulário fora do coreano. Exige mesma modalidade e idiomas. Considera também a leitura japonesa e o pinyin quando presentes. Prévia, cache e atualização de notas não substituem a validação linguística.
- MULTILANG_AUDIO_WORKERS=2 habilita síntese paralela do par de áudio no Azure direto em frequência, listas e destaques. MULTILANG_OVERLAP_AUDIO=true permite iniciar o áudio durante a produção textual nesses fluxos, exceto coreano e latim. Os padrões são 1 e false. As opções antigas de Highlight alemão continuam funcionando. A leitura SQL em lotes de até 500 itens preserva consultas individuais para japonês, coreano e operações com limite explícito.
- Não aplicar esses recursos aos geradores independentes de fundamentos, fonética ou gramática. Validar qualidade e desempenho reais por língua antes de ativar concorrência por padrão.
