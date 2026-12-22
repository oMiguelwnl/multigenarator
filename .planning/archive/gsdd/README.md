# Arquivo do GSDD

O CLI e os pontos de entrada do GSDD foram retirados. `config.json` e
`generation-manifest.json` foram arquivados sem alterações: registram a
configuração histórica e a proveniência dos artefatos gerados. Não são
configuração ativa nem instruções para reinstalar o runtime. Os caminhos do
manifesto referem-se à árvore anterior à remoção.

O ponto de recuperação é o commit `d0778339b36cf8d035d6a615501d390d45c8bee4`.
Consulte a árvore desse commit em um checkout separado se precisar examinar
o runtime ou reproduzir uma verificação histórica. Os marcos, fases, pesquisas,
tarefas rápidas e o roadmap continuam em `.planning/`.

Até a adoção explícita de outro fluxo, siga as instruções manuais em
[AGENTS.md](../../../AGENTS.md). Este arquivo não ativa TLC, não altera o
parecer da V4 e não autoriza integração de mudanças do Roadmap 4.