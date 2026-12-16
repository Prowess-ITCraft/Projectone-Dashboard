import { useState } from 'react';
import { EmptyState, ErrorState, LoadingState, Notice } from '@/components';
import { useActor } from '@/app/actor';
import { useApi, useApiQuery } from '@/data/api';
import { moduleLabel } from '@/domain/modules';
import { can } from '@/domain/permissions';
import { AddStepDialog } from './checklist/AddStepDialog';
import { EngineerBlock } from './checklist/EngineerBlock';
import { useAutoRefresh } from './checklist/useAutoRefresh';
import { useWrite } from './checklist/useWrite';
import { useStepLookup } from './lookup/useStepLookup';

export const NO_STEPS = 'No checklist yet. It appears here once your Admin publishes it.';

/* One block per published checklist, named after its module; two of one module type are numbered */
function blocksOf(checklists, steps, paths = []) {
  const names = checklists.map((c) => (c.moduleType ? moduleLabel(c.moduleType) : 'Whole project'));
  return checklists.map((checklist, i) => {
    const twins = names.filter((n) => n === names[i]).length > 1;
    // a step that does not apply on this path is not shown and not counted
    const own = steps.filter((s) => s.checklistId === checklist.id);
    const shown = own.filter((s) => s.applies !== false);
    return {
      checklist,
      name: twins ? `${names[i]} ${names.slice(0, i + 1).filter((n) => n === names[i]).length}` : names[i],
      steps: shown,
      hidden: own.length - shown.length,
      path: paths.find((p) => p.checklistId === checklist.id) ?? null,
    };
  });
}

/*
  The engineer's checklists: published ones only, one block per component. The server decides what is allowed; the
  screen only leaves out what cannot work, including every write control on a handed-over (view only) project.
*/
export default function ChecklistTab({ projectId, viewOnly = false }) {
  const { actor } = useActor();
  const api = useApi();
  const [write, state] = useWrite();
  const [adding, setAdding] = useState(false);
  const { data, error, loading, reload } = useApiQuery(
    async (api) => {
      const [checklists, checklist] = await Promise.all([api.listChecklists(projectId), api.getChecklist(projectId)]);
      return { checklists: checklists.filter((c) => c.status === 'published'), ...checklist };
    },
    [projectId],
  );
  useAutoRefresh(reload);
  const lookup = useStepLookup(projectId, data?.steps);

  if (loading) return <LoadingState label="Loading the checklist" />;
  if (!data) return <ErrorState title="The checklist could not be loaded" message={error?.message} onRetry={reload} />;

  const allowed = {
    complete: can(actor, 'complete_step'),
    upload: can(actor, 'upload_evidence'),
    comment: can(actor, 'comment_step'),
    add: can(actor, 'add_step'),
  };
  const blocks = blocksOf(data.checklists, data.steps, data.paths);
  const mayAdd = allowed.add && !viewOnly;
  const dialogOpen = adding && mayAdd && blocks.length > 0;

  const openDialog = (open) => {
    state.clear();
    setAdding(open);
  };
  const save = async (checklistId, step) => {
    if ((await write(() => api.addOwnStep(projectId, checklistId, step))) === 'ok') setAdding(false);
  };

  return (
    <div className="stack">
      {error && <Notice tone="warning">The latest changes could not be loaded. {error.message}</Notice>}
      {/* shown here when the dialog is not: a refusal can take the dialog away, as after a handover */}
      {state.error && !dialogOpen && <Notice tone="error">{state.error}</Notice>}
      {blocks.length ? (
        <>
          <div className="ck-top">
            <p className="note">Steps are done in order. A step opens once the one before it is complete.</p>
            {mayAdd && (
              <button type="button" className="btn ghost sm" disabled={state.busy} onClick={() => openDialog(true)}>
                Add a step
              </button>
            )}
          </div>
          {blocks.map(({ checklist, name, steps, path, hidden }) => (
            <EngineerBlock
              key={checklist.id}
              projectId={projectId}
              name={name}
              steps={steps}
              path={path}
              hidden={hidden}
              limits={data.limits}
              actorId={actor?.id}
              allowed={allowed}
              viewOnly={viewOnly}
              lookup={lookup}
            />
          ))}
        </>
      ) : (
        <EmptyState>{NO_STEPS}</EmptyState>
      )}
      {dialogOpen && (
        <AddStepDialog blocks={blocks} busy={state.busy} error={state.error} onSave={save} onClose={() => openDialog(false)} />
      )}
    </div>
  );
}
