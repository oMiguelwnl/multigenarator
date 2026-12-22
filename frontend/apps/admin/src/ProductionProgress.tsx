import type { Production, ProductionProgress } from './production-api';
import { modelCost, statusLabels } from './production-api';

const number = (n: number, digits = 0) => n.toLocaleString('pt-BR', {
  minimumFractionDigits: digits, maximumFractionDigits: digits,
});
const duration = (seconds: number) => `${Math.floor(seconds / 60)} min ${seconds % 60} s`;

function Meter({ label, total, done, attention = 0 }: {
  label: string; total: number; done: number; attention?: number;
}) {
  if (!total) return null;
  return <div className="run-meter" role="progressbar" aria-label={label} aria-valuemin={0}
    aria-valuenow={Math.min(total, done)} aria-valuemax={total}>
    <span style={{ width: (done - attention) / total * 100 + '%' }}/>
    <span style={{ width: attention / total * 100 + '%' }}/>
  </div>;
}

function audioTotal(p: ProductionProgress) {
  return p.repairing ? 0 : p.perCard * p.accepted;
}

export function ProductionStatus({ job }: { job: Production }) {
  const p = job.progress;
  if (job.status !== 'running' || !p?.total) return statusLabels[job.status];
  if (job.stage === 'Exportação') return 'Exportando pacote';
  const audio = p.audio !== null;
  const done = p.audio ?? p.processed;
  const total = audio ? audioTotal(p) : p.total;
  const label = audio ? 'Áudio' : p.repairing ? 'Correção' : 'Textos';
  return <div className="run-compact">
    {label} · {number(done)}{total > 0 && <> de {number(total)}
      <Meter label={label} done={done} total={total} attention={audio ? p.failedAudio : p.review}/>
      <small>Faltam {number(Math.max(0, total - done))}</small></>}
  </div>;
}

function Metric({ label, value, color }: { label: string; value: string; color?: 'ok' | 'warn' }) {
  return <div><dt>{label}</dt><dd className={color}>{value}</dd></div>;
}

export function ProgressPanel({ job, disconnected }: { job: Production; disconnected: boolean }) {
  const p = job.progress;
  if (!p) return null;
  const cost = modelCost(p, job);
  const running = job.status === 'running';
  const updated = Date.parse(job.updatedAt);
  const stale = running && (disconnected || Date.now() - updated > 90000);
  const elapsed = Math.max(0, Math.floor(((running && !stale ? Date.now() : updated) - Date.parse(p.startedAt)) / 1000));
  const remaining = Math.max(0, p.total - p.processed);
  const rate = p.textSeconds > 0 ? p.processed * 60 / p.textSeconds : 0;
  const expected = audioTotal(p);
  const audio = p.audio ?? 0;
  return <section className="panel run-panel" aria-label="Progresso da produção">
    <header className="run-line">
      <strong>{p.repairing ? 'Tentativa de correção' : 'Produção'} · {duration(elapsed)}</strong>
      <span>{stale ? 'Sem dados recentes · ' : ''}Última atualização às {new Date(updated).toLocaleTimeString('pt-BR')}</span>
    </header>
    {p.total > 0 && <div className="run-section">
      <div className="run-line"><h2>Textos processados</h2>
        <strong>{number(p.processed)} de {number(p.total)} · {number(100 * p.processed / p.total, 1)}%</strong>
      </div>
      <Meter label="Textos processados" done={p.processed} total={p.total} attention={p.review}/>
      <dl>
        <Metric label="Faltam" value={number(remaining)}/>
        <Metric label="Aceitos" value={number(p.accepted)} color="ok"/>
        <Metric label="Para revisão" value={number(p.review)} color="warn"/>
        <Metric label="Tentativas de reparo" value={number(p.repairs)}/>
      </dl>
      {rate > 0 && <p>{number(rate, 1)} textos/min
        {running && !stale && remaining > 0 && p.processed >= 3 && <> · Cerca de {number(Math.ceil(remaining / rate))} min para terminar os textos</>}
      </p>}
      {p.blocked > 0 && <p className="warn">Bloqueios temporários de chamadas ao provedor · {number(p.blocked)}</p>}
      {!!p.alternativesAccepted && <p>Textos aprovados com a segunda frase · {number(p.alternativesAccepted)}</p>}
    </div>}
    <div className="run-section">
      <div className="run-line"><h2>Áudio</h2>
        {p.audio !== null && <strong>{number(audio - p.failedAudio)}{expected > 0 && <> de {number(expected)}</>} gravações prontas</strong>}
      </div>
      {p.audioReduced && <p className="warn">O provedor limitou as solicitações. A síntese passou a uma gravação por vez.</p>}
      {p.audio === null ? <p>{running && job.execution?.overlapAudio ? 'Os pares são preparados à medida que os textos são aprovados.' : running ? 'A síntese começa após a validação dos textos.' : 'A síntese não foi iniciada.'}</p> : <>
        <Meter label="Gravações processadas" done={audio} total={expected} attention={p.failedAudio}/>
        <dl>
          {expected > 0 && <Metric label="Faltam processar" value={number(Math.max(0, expected - audio))}/>}
          {p.perCard === 2 && <Metric label="Pares palavra e frase" value={number(p.pairs)}/>}
          <Metric label="Reutilizadas" value={number(p.reusedAudio)}/>
          <Metric label="Falhas" color={p.failedAudio ? 'warn' : undefined} value={number(p.failedAudio)}/>
        </dl>
      </>}
    </div>
    <div className="run-section">
      <h2>Chamadas e consumo</h2>
      {!!job.priorRequests && <p>O custo e a cobertura incluem as tentativas anteriores. Os demais contadores mostram esta etapa.</p>}
      <dl>
        <Metric label="Chamadas ao modelo" value={number(p.requests)}/>
        <Metric label="Tokens informados" value={p.tokens === null ? '—' : number(p.tokens)}/>
        <Metric label={cost.partial ? 'Custo parcial do modelo' : 'Custo do modelo'} value={cost.value === null ? 'Indisponível' : 'US$ ' + number(cost.value, 7)}/>
        <Metric label="Chamadas com preço" value={cost.coverage === null ? '—' : number(cost.coverage, 1) + '%'} color={cost.partial ? 'warn' : undefined}/>
        <Metric label="Sínteses de áudio" value={number(p.syntheses)}/>
      </dl>
      <p>Cache de texto · {number(p.hits)} acertos em {number(p.cache)} consultas
        {p.ram !== null && <> · RAM do gerador · {number(p.ram)} MiB</>}</p>
      {cost.requests > 0 && <p>{cost.value !== null ? `Custo informado em ${number(cost.priced)} de ${number(cost.requests)} chamadas, sem áudio.` : 'Custo não informado pelo modelo.'}</p>}
    </div>
    {(p.imported !== null || p.exported !== null) && <footer className="panel-footer">
      {p.imported !== null && <span>{number(p.imported)} destaques · {number(p.duplicates)} repetições · {number(p.excluded)} bloqueados na importação</span>}
      {p.exported !== null && <strong>{number(p.exported)} cartões exportados</strong>}
    </footer>}
  </section>;
}
