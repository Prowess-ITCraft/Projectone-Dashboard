import { useState } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';
import { EmptyState, ErrorState, Icon, LoadingState, Notice } from '@/components';
import { useActor } from '@/app/actor';
import { useApi, useApiQuery } from '@/data/api';
import { moduleLabel } from '@/domain/modules';
import { can } from '@/domain/permissions';
import { AddStepDialog } from './checklist/AddStepDialog';
import { ChecklistCards } from './checklist/ChecklistCards';
import { EngineerBlock } from './checklist/EngineerBlock';
import { useAutoRefresh } from './checklist/useAutoRefresh';
import { useWrite } from './checklist/useWrite';
import { useStepLookup } from './lookup/useStepLookup';

export const NO_STEPS = 'No checklist yet. It appears here once your Admin publishes it.';

/*
  What a checklist is called, the same words as on the Admin's page: the module's type, with the order line when the
  project has two of that type. The server says where the module stands: `modulePosition` is null for a checklist of
  no current module.
*/
function nameOf({ moduleType, moduleRef, modulePosition, lineTitle }) {
  if (!moduleType || (modulePosition === null && !moduleRef)) return 'Whole project';
  if (modulePosition === null) return `${moduleLabel(moduleType)} (no longer in the order)`;
  return lineTitle ? `${moduleLabel(moduleType)}: ${lineTitle}` : moduleLabel(moduleType);
}

/* One block per published checklist, in the order they were made */
function blocksOf(checklists, steps, paths = []) {
  return checklists.map((checklist) => {
    // a step that does not apply on this path is not shown and not counted
    const own = steps.filter((s) => s.checklistId === checklist.id);
    const shown = own.filter((s) => s.applies !== false);
    return {
      checklist,
      name: nameOf(checklist),
      steps: shown,
      hidden: own.length - shown.length,
      path: paths.find((p) => p.checklistId === checklist.id) ?? null,
    };
  });
}

/* The Admin's order of modules, then the checklists of no current module, oldest first */
const placeOf = ({ checklist }) => checklist.modulePosition ?? Number.MAX_SAFE_INTEGER;

/* In the address in place of a checklist id: the checklist that holds the next step to do (the Continue button) */
export const NEXT = 'next';

/*
  The engineer's checklists: published ones only, a card for each, and one of them open at a time at its own address
  (`checklist/:checklistId`). The server decides what is allowed; the
  screen only leaves out what cannot work, including every write control on a handed-over (view only) project.
*/
export default function ChecklistTab({ projectId, viewOnly = false }) {
  const { checklistId } = useParams();
  const { actor } = useActor();
  const api = useApi();
  const [write, state] = useWrite();
  const [adding, setAdding] = useState(null); // the checklist a step is being added to
  const { data, error, loading, reload } = useApiQuery(
    async (api, options) => {
      const [checklists, checklist] = await Promise.all([api.listChecklists(projectId, options), api.getChecklist(projectId, options)]);
      return { checklists: checklists.filter((c) => c.status === 'published'), ...checklist };
    },
    [projectId],
  );
  useAutoRefresh(reload);
  // the policy sheets are read only for the checklist that is open
  const lookup = useStepLookup(
    projectId,
    data?.steps.filter((s) => s.checklistId === checklistId),
  );

  if (loading) return <LoadingState label="Loading the checklist" />;
  if (!data) return <ErrorState title="The checklist could not be loaded" message={error?.message} onRetry={reload} />;

  const allowed = {
    complete: can(actor, 'complete_step'),
    upload: can(actor, 'upload_evidence'),
    comment: can(actor, 'comment_step'),
    add: can(actor, 'add_step'),
  };
  const made = blocksOf(data.checklists, data.steps, data.paths);
  const blocks = [...made].sort((a, b) => placeOf(a) - placeOf(b));
  const list = `/projects/${projectId}/checklist`;

  if (checklistId === NEXT) {
    // the same checklist the server takes the next step from: the oldest one that is not finished
    const next = made.find((b) => b.steps.some((s) => s.state !== 'complete'));
    return <Navigate to={next ? `${list}/${next.checklist.id}` : list} replace />;
  }

  const block = blocks.find((b) => b.checklist.id === checklistId);
  const mayAdd = allowed.add && !viewOnly;
  const dialogOpen = Boolean(block) && adding === block.checklist.id && mayAdd;

  const openDialog = (open) => {
    state.clear();
    setAdding(open ? block.checklist.id : null);
  };
  const save = async (id, step) => {
    if ((await write(() => api.addOwnStep(projectId, id, step))) === 'ok') setAdding(null);
  };

  const back = (
    <Link to={list} className="back ck-back">
      <Icon name="ArrowLeft" size={14} />
      All checklists
    </Link>
  );

  // a draft is not in the data at all, so it looks the same as a checklist that does not exist
  if (checklistId && !block) {
    return (
      <div className="stack">
        {back}
        <ErrorState title="This checklist could not be opened" message="It was not found." onRetry={reload} />
      </div>
    );
  }

  return (
    <div className="stack">
      {block && back}
      {error && <Notice tone="warning">The latest changes could not be loaded. {error.message}</Notice>}
      {/* shown here when the dialog is not: a refusal can take the dialog away, as after a handover */}
      {state.error && !dialogOpen && <Notice tone="error">{state.error}</Notice>}
      {block ? (
        <>
          <div className="ck-top">
            <p className="note">Steps are done in order. A step opens once the one before it is complete.</p>
            {mayAdd && (
              <button type="button" className="btn ghost sm" disabled={state.busy} onClick={() => openDialog(true)}>
                Add a step
              </button>
            )}
          </div>
          <EngineerBlock
            key={block.checklist.id}
            projectId={projectId}
            name={block.name}
            steps={block.steps}
            path={block.path}
            hidden={block.hidden}
            limits={data.limits}
            actorId={actor?.id}
            allowed={allowed}
            viewOnly={viewOnly}
            lookup={lookup}
          />
        </>
      ) : blocks.length ? (
        <ChecklistCards blocks={blocks} base={list} />
      ) : (
        <EmptyState>{NO_STEPS}</EmptyState>
      )}
      {dialogOpen && <AddStepDialog block={block} busy={state.busy} error={state.error} onSave={save} onClose={() => openDialog(false)} />}
    </div>
  );
}
