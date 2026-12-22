import { LANGUAGE_CODES } from './anki-preview.ts';
import type { Draft, Execution } from './model';
import { studioApi } from './studio-api.ts';

export const materialLabels = {
  frequency: 'Frequência', 'word-list': 'Lista personalizada', highlights: 'Destaques de leitura',
  foundations: 'Escrita e fundamentos', phonetics: 'Pronúncia e fonética', grammar: 'Gramática', latin: 'Latim clássico',
} as const;
export type Material = keyof typeof materialLabels;
export type Catalog = Record<string, Material[]>;
export type ProductionProgress = {
  startedAt: string; repairing: boolean;
  total: number; processed: number; accepted: number; review: number; textSeconds: number;
  imported: number | null; duplicates: number; excluded: number;
  audio: number | null; failedAudio: number; reusedAudio: number; perCard: number;
  pairs: number; syntheses: number; repairs: number; blocked: number;
  alternativesAccepted?: number; audioReduced?: boolean;
  requests: number; tokens: number | null; cost: number | null; priced: number;
  cache: number; hits: number; ram: number | null; exported: number | null;
};
export type Production = {
  id: string; name: string; language: string; supportLanguage: string; kind: Material;
  status: 'queued' | 'running' | 'completed' | 'failed' | 'review'; stage: string; message: string;
  updatedAt: string; jobId: string | null; canDownload: boolean;
  progress?: ProductionProgress | null;
  priorRequests?: number;
  priorPriced?: number;
  priorCost?: number;
  highlightInput?: 'text' | 'vocabulary' | null;
  execution?: Execution | null;
  updateFrom?: string | null;
};
export const statusLabels = { queued: 'Na fila', running: 'Em andamento', completed: 'Concluída', failed: 'Falhou', review: 'Revisão pendente' };
export const languageName = (code: string) => Object.keys(LANGUAGE_CODES).find(label => LANGUAGE_CODES[label] === code) ?? code;
export const materialId = (label: string) => (Object.keys(materialLabels) as Material[]).find(id => materialLabels[id] === label);
export const usesStudyLanguage = (draft: Draft) => materialId(draft.kind) === 'highlights' && draft.language !== 'Coreano';

export function capabilities(draft: Draft) {
  const kind = materialId(draft.kind);
  const lang = LANGUAGE_CODES[draft.language];
  const vocabulary = kind === 'highlights' && draft.highlightInput === 'vocabulary';
  const audio = kind === 'frequency' || kind === 'word-list' || kind === 'highlights';
  return {
    audio, overlap: audio && !['ko', 'la'].includes(lang),
    strategy: vocabulary && lang === 'de',
    update: lang !== 'ko' && (vocabulary || kind === 'word-list'),
  };
}

export function updateCandidates(draft: Draft, jobs: Production[]) {
  if (!capabilities(draft).update) return [];
  const language = LANGUAGE_CODES[draft.language];
  const support = usesStudyLanguage(draft) ? language : draft.supportLanguage;
  return jobs.filter(job => job.id !== draft.id && job.status === 'completed' && job.jobId &&
    job.kind === materialId(draft.kind) && job.language === language && job.supportLanguage === support &&
    (job.kind !== 'highlights' || job.highlightInput === 'vocabulary'));
}

export function modelCost(p: Pick<ProductionProgress, 'requests' | 'priced' | 'cost'>,
  prior: Pick<Production, 'priorRequests' | 'priorPriced' | 'priorCost'> = {}) {
  const requests = p.requests + (prior.priorRequests ?? 0);
  const priced = (p.cost == null ? 0 : Math.min(p.priced, p.requests)) + (prior.priorPriced ?? 0);
  return {
    requests, priced,
    coverage: requests ? 100 * priced / requests : null,
    partial: priced > 0 && priced < requests,
    value: priced ? (p.cost ?? 0) + (prior.priorCost ?? 0) : null,
  };
}

export async function startProduction(draft: Draft, id: string): Promise<Production> {
  const kind = materialId(draft.kind);
  if (!kind) throw new Error('Selecione um tipo de material disponível.');
  const file = kind === 'highlights' || kind === 'word-list' ? draft.attachment?.file : undefined;
  const allowed = capabilities(draft);
  const execution: Execution = {};
  if (allowed.audio && draft.execution?.audioWorkers) execution.audioWorkers = draft.execution.audioWorkers;
  if (allowed.overlap && draft.execution?.overlapAudio !== undefined) execution.overlapAudio = draft.execution.overlapAudio;
  if (allowed.strategy && draft.execution?.sentenceStrategy) execution.sentenceStrategy = draft.execution.sentenceStrategy;
  return studioApi('productions', 'POST', {
    ...(Object.keys(execution).length && { execution }),
    ...(allowed.update && draft.updateFrom && { updateFrom: draft.updateFrom }),
    id, name: draft.name.trim(), language: LANGUAGE_CODES[draft.language],
    ...(!usesStudyLanguage(draft) && { supportLanguage: draft.supportLanguage }),
    kind, ...(kind === 'frequency' ? { level: draft.level ?? 1 } : {}),
    ...(kind === 'highlights' ? { highlightInput: draft.highlightInput ?? 'text' } : {}),
    ...(file ? { sourceText: await file.text(), sourceExtension: file.name.split('.').pop()?.toLowerCase() } : {}),
  });
}

export type RepairAction = 'repair' | 'audio' | 'export' | 'partial';

export function repairProduction(id: string, attempt: string, action: RepairAction = 'repair'): Promise<Production> {
  return studioApi(`productions/${id}/repair`, 'POST', { id: attempt, ...(action === 'repair' ? {} : { action }) });
}
