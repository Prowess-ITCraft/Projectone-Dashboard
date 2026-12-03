import { useEffect } from 'react';
import { EmptyState, ErrorState, LoadingState, Notice } from '@/components';
import { useApiQuery } from '@/data/api';
import { moduleLabel } from '@/domain/modules';
import { lockedByStatus } from '@/domain/projects';
import { CHECKLIST_REFRESH_MS } from './ChecklistTab';
import { ChecklistBlock } from './checklist/ChecklistBlock';

export const NO_COMPONENTS = 'No components yet. Checklists appear here once the order lines are classified and confirmed.';

/* One block per module, then any checklist that belongs to no current module, so none is ever hidden */
function blocksOf(modules, lines, checklists) {
  const names = modules.map((m) => moduleLabel(m.moduleType));
  const blocks = modules.map((m, i) => {
    // two modules of one type are told apart by their order line
    const line = names.indexOf(names[i]) !== names.lastIndexOf(names[i]) && lines.find((l) => l.id === m.productLineId);
    return {
      key: m.id,
      name: line ? `${names[i]}: ${line.title}` : names[i],
      module: m,
      checklist: checklists.find((c) => c.moduleRef === m.id),
    };
  });
  const rest = checklists.filter((c) => !modules.some((m) => m.id === c.moduleRef));
  return [
    ...blocks,
    ...rest.map((c) => ({
      key: c.id,
      name: c.moduleRef ? `${moduleLabel(c.moduleType)} (no longer in the order)` : 'Whole project',
      checklist: c,
    })),
  ];
}

/* The Admin's side of a project's checklists. The engineer's own screen is ChecklistTab. */
export default function AdminChecklists({ snapshot }) {
  const { project, modules, lines } = snapshot;
  const { data, error, loading, reload } = useApiQuery(
    async (api) => {
      const [checklists, { steps }] = await Promise.all([api.listChecklists(project.id), api.getChecklist(project.id)]);
      return { checklists, steps };
    },
    [project.id],
  );
  // only the "optional" tag depends on this, so a failure leaves the tag out and nothing else
  const versions = [...new Set((data?.steps ?? []).map((s) => s.sopVersionId).filter(Boolean))].sort();
  const optional = useApiQuery((api) => (versions.length ? api.getOptionalSopStepIds(versions) : Promise.resolve([])), [versions.join()]);

  /* Engineers work in their own sessions, so ask again every few seconds and when the tab comes back to the front */
  useEffect(() => {
    const again = () => document.visibilityState === 'visible' && reload();
    const timer = setInterval(again, CHECKLIST_REFRESH_MS);
    document.addEventListener('visibilitychange', again);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', again);
    };
  }, [reload]);

  if (loading) return <LoadingState label="Loading the checklists" />;
  if (!data) return <ErrorState title="The checklists could not be loaded" message={error?.message} onRetry={reload} />;

  const why = lockedByStatus(project);
  const optionalIds = new Set(optional.data ?? []);
  const blocks = blocksOf(modules, lines, data.checklists);

  return (
    <div className="stack">
      {why && <Notice tone="warning">{why} Checklists can be read but not changed.</Notice>}
      {error && <Notice tone="warning">The latest changes could not be loaded. {error.message}</Notice>}
      {blocks.length ? (
        blocks.map(({ key, name, module, checklist }) => (
          <ChecklistBlock
            key={key}
            projectId={project.id}
            name={name}
            module={module}
            checklist={checklist}
            steps={checklist ? data.steps.filter((s) => s.checklistId === checklist.id) : []}
            optional={optionalIds}
            why={why}
          />
        ))
      ) : (
        <EmptyState>{NO_COMPONENTS}</EmptyState>
      )}
    </div>
  );
}
