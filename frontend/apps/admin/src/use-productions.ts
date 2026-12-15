import { useEffect, useState } from 'react';
import { studioApi } from './studio-api';
import type { Catalog, Production } from './production-api';

export function useProductions() {
  const [items, setItems] = useState<Production[]>([]);
  const [catalog, setCatalog] = useState<Catalog>({});
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let loadedCatalog = false;
    async function load() {
      try {
        const [jobs, capabilities] = await Promise.all([
          studioApi('productions', 'GET', undefined, controller.signal),
          loadedCatalog ? undefined : studioApi('productions/catalog', 'GET', undefined, controller.signal),
        ]);
        if (controller.signal.aborted) return;
        if (capabilities) { setCatalog(capabilities); loadedCatalog = true; }
        setItems(jobs); setError('');
        if (jobs.some((item: Production) => ['running', 'queued'].includes(item.status))) {
          timer = setTimeout(load, 2000);
        }
      } catch (e) {
        if (controller.signal.aborted) return;
        setError(e instanceof Error ? e.message : 'Falha ao consultar as produções.');
        timer = setTimeout(load, 5000);
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [revision]);
  return { items, catalog, error, refresh: () => setRevision(n => n + 1) };
}
