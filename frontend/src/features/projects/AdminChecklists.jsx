import { EmptyState, ErrorState, LoadingState, Notice } from '@/components';
import { useApiQuery } from '@/data/api';
import { moduleLabel } from '@/domain/modules';
import { lockedByStatus } from '@/domain/projects';
import { ChecklistBlock } from './checklist/ChecklistBlock';
import { reviewOf } from './checklist/review';
import { useAutoRefresh } from './checklist/useAutoRefresh';
import { useStepLookup } from './lookup/useStepLookup';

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

/* A published checklist shows only the steps that apply on its path; a draft shows every step so it can be edited */
function stepsOf(checklist, data) {
  const own = checklist ? data.steps.filter((s) => s.checklistId === checklist.id) : [];
  const published = checklist?.status === 'published';
  const shown = published ? own.filter((s) => s.applies !== false) : own;
  return {
    steps: shown,
    hidden: own.length - shown.length,
    path: published ? (data.paths.find((p) => p.checklistId === checklist.id) ?? null) : null,
  };
}

/* Not a link: the address after # is the app's own route */
const goTo = (checklist) => document.getElementById(`checklist-${checklist.id}`)?.scrollIntoView();

/* The Admin's side of a project's checklists. The engineer's own screen is ChecklistTab. */
export default function AdminChecklists({ snapshot }) {
  const { project, modules, lines } = snapshot;
  const { data, error, loading, reload } = useApiQuery(
    async (api, options) => {
      const [checklists, { steps, paths }] = await Promise.all([
        api.listChecklists(project.id, options),
        api.getChecklist(project.id, options),
      ]);
      return { checklists, steps, paths };
    },
    [project.id],
  );
  useAutoRefresh(reload);
  const lookup = useStepLookup(project.id, data?.steps);

  if (loading) return <LoadingState label="Loading the checklists" />;
  if (!data) return <ErrorState title="The checklists could not be loaded" message={error?.message} onRetry={reload} />;

  const why = lockedByStatus(project);
  const blocks = blocksOf(modules, lines, data.checklists).map((b) => ({ ...b, ...stepsOf(b.checklist, data) }));
  const waiting = blocks
    .filter((b) => b.checklist?.status === 'published')
    .map((b) => ({ ...b, count: reviewOf(b.steps).waiting }))
    .filter((b) => b.count > 0);

  return (
    <div className="stack">
      {why && <Notice tone="warning">{why} Checklists can be read but not changed.</Notice>}
      {error && <Notice tone="warning">The latest changes could not be loaded. {error.message}</Notice>}
      {waiting.length > 0 && (
        <Notice title="Waiting for review">
          <ul className="ck-waiting">
            {waiting.map((b) => (
              <li key={b.key}>
                <button type="button" className="mw-link" onClick={() => goTo(b.checklist)}>
                  {`${b.name} (${b.count})`}
                </button>
              </li>
            ))}
          </ul>
        </Notice>
      )}
      {blocks.length ? (
        blocks.map(({ key, name, module, checklist, steps, hidden, path }) => (
          <ChecklistBlock
            key={key}
            projectId={project.id}
            name={name}
            module={module}
            checklist={checklist}
            steps={steps}
            hidden={hidden}
            path={path}
            why={why}
            lookup={lookup}
          />
        ))
      ) : (
        <EmptyState>{NO_COMPONENTS}</EmptyState>
      )}
    </div>
  );
}
