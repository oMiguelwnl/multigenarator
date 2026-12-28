import assert from 'node:assert/strict';
import test from 'node:test';
import { modelCost, repairProduction, startProduction, updateCandidates } from './production-api.ts';
import { productionResult } from './result-api.ts';
import { matchesModelFilter } from './model-filter.ts';

test('provider filters depend on catalog IDs, never on display names', () => {
  assert.ok(matchesModelFilter('openrouter', 'vendor/model:free'));
  assert.ok(matchesModelFilter('openrouter', 'openrouter/free'));
  assert.ok(!matchesModelFilter('openrouter', 'vendor/free-model'));
  assert.ok(!matchesModelFilter('openrouter', 'vendor/model:free:paid'));
  assert.ok(matchesModelFilter('codex', 'gpt-6-luna'));
  assert.ok(matchesModelFilter('codex', 'gpt-5.6-luna'));
  assert.ok(!matchesModelFilter('codex', 'vendor/luna'));
});

Object.defineProperty(globalThis, 'location', { value: new URL('http://127.0.0.1/') });
function recordRequests(t) {
  const received: Request[] = [];
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    received.push(new Request(new URL(url, location.href), init));
    return Response.json({});
  });
  return received;
}

test('production submits only the options and source allowed by the material', async t => {
  const calls = recordRequests(t);
  const attachment = { file: new File(['uno\ndos'], 'palabras.TXT'), previewTruncated: false };
  const draft = { id: 'a', name: '  Curso ', language: 'Espanhol', supportLanguage: 'en', level: 2, attachment } as const;
  await startProduction({ ...draft, kind: 'Frequência' }, draft.id);
  await startProduction({ ...draft, kind: 'Lista personalizada' }, draft.id);
  await startProduction({ ...draft, kind: 'Destaques de leitura', highlightInput: 'vocabulary' }, draft.id);
  const common = { id: 'a', name: 'Curso', language: 'es', supportLanguage: 'en' };
  const source = { sourceText: 'uno\ndos', sourceExtension: 'txt' };
  assert.deepEqual(await Promise.all(calls.map(request => request.json())), [
    { ...common, kind: 'frequency', level: 2 }, { ...common, ...source, kind: 'word-list' },
    { id: 'a', name: 'Curso', language: 'es', ...source, kind: 'highlights', highlightInput: 'vocabulary' },
  ]);
});

test('repair sends its own retry identity to the production', async t => {
  const calls = recordRequests(t);
  await repairProduction('job', 'attempt');
  assert.equal(new URL(calls[0].url).pathname, '/studio-api/productions/job/repair');
  assert.equal(calls[0].method, 'POST');
  assert.deepEqual(await calls[0].json(), { id: 'attempt' });
});

test('review requests retain search terms, note revisions and raw PNG bytes', async t => {
  const calls = recordRequests(t);
  const api = productionResult('job');
  const note = { id: '9007199254740993', revision: 'rev', title: 'hola', model: 'words', fields: [] };
  await api.page('café & chá', 25, new AbortController().signal);
  await api.edit(note, { Definition: 'bebida' });
  await api.upload(note, 'Picture', new File([Uint8Array.of(137, 80)], 'pic.png'));
  await api.edit(note, { Picture: '' });
  assert.deepEqual(Object.fromEntries(new URL(calls[0].url).searchParams), { q: 'café & chá', offset: '25', limit: '25' });
  assert.equal(calls[1].method, 'PATCH');
  assert.deepEqual(await calls[1].json(), { revision: 'rev', fields: { Definition: 'bebida' } });
  assert.equal(new URL(calls[1].url).pathname, '/studio-api/productions/job/result/9007199254740993');
  assert.equal(calls[2].method, 'PUT');
  assert.equal(calls[2].headers.get('Content-Type'), 'image/png');
  assert.deepEqual(new Uint8Array(await calls[2].arrayBuffer()), Uint8Array.of(137, 80));
  assert.equal(new URL(calls[2].url).searchParams.get('revision'), 'rev');
  assert.equal(new URL(calls[2].url).searchParams.get('field'), 'Picture');
  assert.deepEqual(await calls[3].json(), { revision: 'rev', fields: { Picture: '' } });
});

test('update candidates require the same mode and language, and completed jobs', async t => {
  const calls = recordRequests(t);
  const draft = { id: 'new', language: 'Alemão', supportLanguage: 'pt', name: 'Exemplos',
    kind: 'Destaques de leitura', highlightInput: 'vocabulary', updateFrom: 'old',
    execution: { audioWorkers: 2, overlapAudio: true, sentenceStrategy: 'on_repair' } } as const;
  const old = { id: 'old', language: 'de', supportLanguage: 'de', kind: 'highlights',
    jobId: 'backend-id', status: 'completed', highlightInput: 'vocabulary' };
  assert.deepEqual(updateCandidates(draft, [old, { ...old, language: 'es' }, { ...old, status: 'failed' },
    { ...old, highlightInput: 'text' }, { ...old, jobId: null }]), [old]);
  await startProduction(draft, draft.id);
  const request = await calls[0].json();
  assert.equal(request.updateFrom, 'old');
  assert.deepEqual(request.execution, draft.execution);
  await startProduction({ ...draft, language: 'Coreano', highlightInput: 'text' }, 'ko');
  const korean = await calls[1].json();
  assert.deepEqual(korean.execution, { audioWorkers: 2 });
  assert.equal(korean.updateFrom, undefined);
});

test('cost coverage distinguishes missing, partial and free usage', () => {
  assert.deepEqual(modelCost({ requests: 4, priced: 3, cost: 0.03 }), { requests: 4, priced: 3, coverage: 75, partial: true, value: 0.03 });
  assert.deepEqual(modelCost({ requests: 2, priced: 2, cost: 0 }), { requests: 2, priced: 2, coverage: 100, partial: false, value: 0 });
  assert.equal(modelCost({ requests: 2, priced: 0, cost: null }).value, null);
  assert.equal(modelCost({ requests: 0, priced: 0, cost: null }).coverage, null);
  const resumed = modelCost({ requests: 2, priced: 1, cost: 0.01 }, { priorRequests: 2, priorPriced: 2, priorCost: 0.02 });
  assert.equal(resumed.coverage, 75);
  assert.equal(resumed.value, 0.03);
});
