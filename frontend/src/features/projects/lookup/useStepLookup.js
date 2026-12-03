import { useApiQuery } from '@/data/api';
import { useAutoRefresh } from '../checklist/useAutoRefresh';

/*
  The project's lookup table for a checklist screen, read only while some step shows it, and again with the checklist,
  so an upload appears without a reload. `data` is null until the first answer; its `lookup` is null before any upload.
*/
export function useStepLookup(projectId, steps) {
  const needed = (steps ?? []).some((s) => s.lookup);
  const { data, error, reload } = useApiQuery(
    async (api) => (needed ? { lookup: await api.getLookup(projectId) } : null),
    [projectId, needed],
  );
  useAutoRefresh(reload);
  return { data: needed ? data : null, error };
}
