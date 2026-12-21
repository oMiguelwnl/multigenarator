import type { Draft, Execution } from './model';
import { capabilities, type Production } from './production-api';
import { SelectMenu } from './SelectMenu';

type Props = {
  draft: Draft;
  setDraft: (value: Draft) => void;
  candidates: Production[];
  missingBase: boolean;
};

export function ExecutionControls({ draft, setDraft, candidates, missingBase }: Props) {
  const allowed = capabilities(draft);
  const options = draft.execution ?? {};
  const change = (patch: Execution) => setDraft({ ...draft, execution: { ...options, ...patch } });
  return <>
    {allowed.update && <>
      <label>Destino do pacote
        <SelectMenu value={draft.updateFrom ?? ''} onChange={id => setDraft({ ...draft, updateFrom: id || undefined })}
          options={[
            { value: '', label: 'Criar um novo deck' },
            ...(missingBase ? [{ value: draft.updateFrom!, label: 'Produção indisponível' }] : []),
            ...candidates.map(job => ({ value: job.id, label: `Atualizar · ${job.name} · ${new Date(job.updatedAt).toLocaleString('pt-BR')}` })),
          ]}/>
      </label>
      <p role={missingBase ? 'alert' : undefined} className="field-note">{missingBase
        ? 'Escolha outra produção ou crie um novo deck.'
        : draft.updateFrom
          ? 'Anexe a lista completa. O pacote preserva os identificadores das notas compatíveis e mantém o arquivo anterior. Importe o novo pacote no Anki. Notas ausentes não serão apagadas.'
          : candidates.length ? 'Você também pode atualizar uma produção concluída com os mesmos idiomas e material.'
            : 'Nenhuma produção compatível para atualizar. Confira os idiomas e o tipo de material.'}</p>
    </>}
    {allowed.strategy && <>
      <label>Estratégia de frases
        <SelectMenu value={options.sentenceStrategy ?? 'default'} onChange={value => change({ sentenceStrategy: value === 'default' ? undefined : value })}
          options={[
            { value: 'default', label: 'Usar configuração do serviço' },
            { value: 'single', label: 'Uma frase por tentativa' },
            { value: 'dual', label: 'Duas frases candidatas' },
            { value: 'on_repair', label: 'Segunda candidata apenas no reparo' },
          ] as const}/>
      </label>
      <p className="field-note">Com Gemini 2.5 Flash Lite via OpenRouter. Duas candidatas podem consumir mais tokens. Apenas uma frase vai para o cartão.</p>
    </>}
    <label>Geração dos áudios
      <SelectMenu value={String(options.audioWorkers ?? 'default')} onChange={value => change({ audioWorkers: value === '1' ? 1 : value === '2' ? 2 : undefined })}
        options={[
          { value: 'default', label: 'Usar configuração do serviço' },
          { value: '1', label: 'Um áudio por vez' },
          { value: '2', label: 'Palavra e frase em paralelo · experimental' },
        ]}/>
    </label>
    {allowed.overlap && <label>Início da síntese
      <SelectMenu value={String(options.overlapAudio ?? 'default')} onChange={value => change({ overlapAudio: value === 'default' ? undefined : value === 'true' })}
        options={[
          { value: 'default', label: 'Usar configuração do serviço' },
          { value: 'false', label: 'Depois de todos os textos' },
          { value: 'true', label: 'A cada texto aprovado · experimental' },
        ]}/>
    </label>}
    <p className="field-note">As opções experimentais exigem Azure direto e podem atingir o limite de requisições. Valem apenas para esta produção e suas retomadas.</p>
  </>;
}
