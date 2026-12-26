import { useApiQuery } from '@/data/api';
import { useAutoRefresh } from '../checklist/useAutoRefresh';
import { FIREWALL_POLICY } from './constants';

/*
  The project's lookup tables for a checklist screen, read only while some step shows them, and again with the
  checklist, so an upload appears without a reload. `data` is null until the first answer; its `lookup` (the domain
  sheet) and `firewall` (the firewall policy sheet) are null before an upload, and left out when no step shows them.
*/
export function useStepLookup(projectId, steps) {
  const tables = new Set((steps ?? []).filter((s) => s.lookup).map((s) => s.lookup.table));
  const needed = tables.size > 0;
  const wantsFirewall = tables.has(FIREWALL_POLICY);
  const wantsDomain = [...tables].some((t) => t !== FIREWALL_POLICY);
  const { data, error, reload } = useApiQuery(
    async (api, options) =>
      needed
        ? {
            ...(wantsDomain && { lookup: await api.getLookup(projectId, options) }),
            ...(wantsFirewall && { firewall: await api.getFirewallPolicy(projectId, options) }),
          }
        : null,
    [projectId, wantsDomain, wantsFirewall],
  );
  useAutoRefresh(reload);
  return { data: needed ? data : null, error };
}
