export function matchesModelFilter(transport: 'api' | 'openrouter' | 'codex', id: string) {
  if (transport === 'openrouter') return id === 'openrouter/free' || id.endsWith(':free');
  if (transport === 'codex') return /^gpt-\d+(?:\.\d+)?-luna$/.test(id);
  return true;
}
