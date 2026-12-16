import { useApiQuery } from '@/data/api';

/* The work type of each project, by project id. The server works it out; without it every project reads "-". */
export function useWorkTypes() {
  const { data } = useApiQuery(async (api) => (api.listWorkTypes ? api.listWorkTypes() : {}));
  return data ?? {};
}
