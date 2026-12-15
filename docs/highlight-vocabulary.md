# Cards a partir de palavras e expressões

Há duas entradas para esse fluxo: uma lista `.txt` e destaques do Kindle.
O template comum `highlight_card` usa `SortIndex`, `Word`, `IPA`,
`Example Sentence`, `sentence_audio`, `Definition`, `Image` vazio e `word_audio`.
O último campo foi acrescentado sem reordenar os anteriores. O Anki
apresenta primeiro o áudio da palavra e depois o da frase. Os dois usam
o mesmo provedor, a mesma voz e a mesma variante regional. Se um provedor
alternativo trocar a voz de apenas um deles, o sistema rejeita o par.
Para reexportar uma produção antiga com apenas o áudio da frase, complete
o áudio da palavra e atualize os dados da exportação antes de empacotar.

O cartão mantém a mesma paleta nos dois lados, sublinha a palavra quando
há correspondência exata na frase e revela a definição no verso.
Os destaques japoneses preservam o template específico de leitura.

Cada entrada precisa de correspondência no cache lexical configurado.
A definição é gerada com as evidências disponíveis, e o exemplo precisa
corresponder ao sentido escolhido e passar pelas validações de texto.

Nos highlights e nas listas manuais (`word-list`), prefira frases de
**4 a 12 palavras**, como nos decks de
frequência. A margem é de até **14 palavras**, somente quando necessária
para expressar o sentido com naturalidade. Use uma ideia simples, sem
reproduzir o tamanho ou a complexidade do trecho destacado. A validação
aplica o intervalo de 4 a 14; currículos com análise morfológica mantêm
seus próprios limites e unidades de contagem.

Na exportação, `Definition` começa pela classe gramatical abreviada
no idioma do cartão, em cinza, seguida pelo significado na mesma linha.
Por exemplo, `Subst. Ein kurzer Stab mit einer Spitze.` O significado
deve explicar um único sentido com vocabulário simples. A apresentação
não altera o texto original armazenado. O fluxo especializado de coreano
mantém sua política própria de explicações em português.
As listas manuais de mandarim também mantêm sua política específica de
idioma para definições.

Nos cards de inglês, `Definition` fica em inglês tanto no modo normal
quanto nas listas e highlights. No modo normal, `Translation` continua
em português: o idioma da tradução da frase é independente da definição.
Essa regra vale para novas gerações. Para atualizar um deck já exportado,
inicie uma nova geração do deck e exporte o resultado.

## Lista `.txt`

Prefira uma palavra ou expressão por linha:

```text
take off
in spite of
a
```

```bash
uv run multilang generate --language en --source word-list --input-file words.txt
```

Entradas repetidas são deduplicadas. Apóstrofos internos são preservados.
Se a expressão contém um separador como vírgula, coloque-a entre aspas:
`"hello, world"`. Listas densas e separadores continuam sendo aceitos;
uma entrada por linha evita ambiguidades.

## Palavras destacadas no Kindle

Use `--highlight-input vocabulary` quando cada destaque já for uma palavra
ou expressão que você escolheu estudar. Um destaque inteiro vira uma entrada;
ele não é dividido em palavras. Entradas repetidas, inclusive com diferenças
de maiúsculas ou espaços, contam uma vez.

Confira a prévia, que mostra apenas contagens:

```bash
uv run multilang preview-kindle-highlights --language en \
  --input-file "My Clippings.txt" --highlight-input vocabulary
```

Depois gere os cards:

```bash
uv run multilang generate --language en --source highlights \
  --input-file "My Clippings.txt" --highlight-input vocabulary
```

Também são aceitos exports HTML com `noteText`. Títulos e metadados do arquivo
de clippings não entram no vocabulário. No modo de vocabulário, o destaque
identifica a entrada; ele não é enviado como contexto de leitura para a frase.
A tradução de frase é dispensada nesse perfil de highlights, pois não faz
parte do card nem da sua validação. O cartão inclui os dois áudios.

A opção funciona também com `generate --webdav-remote-path` e
`fetch-webdav-highlights`. Informe o mesmo `--highlight-input vocabulary`
ao retomar um job com `--resume`. Trocar o modo de uma execução existente
é recusado; inicie outro job para mudar a interpretação da entrada.

O padrão `--highlight-input text` mantém a extração de palavras de trechos
de leitura. O caminho especializado de coreano continua usando esse modo.

## Expressões e revisão

O exemplo deve conter a expressão completa. Flexões contíguas podem ser
confirmadas por um modelo morfológico local disponível. Sem essa confirmação,
uma correspondência parcial não aprova a frase. Expressões separáveis podem
precisar de uma nova frase com a expressão contígua.

Os testes automatizados usam dados sintéticos e adaptadores controlados.
Uma amostra gerada com seus providers ainda deve ser revisada para avaliar
naturalidade das definições, frases, IPA e áudio.
