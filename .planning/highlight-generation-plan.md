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
