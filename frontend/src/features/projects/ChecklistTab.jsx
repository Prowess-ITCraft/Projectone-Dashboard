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
  Where a module comes in the Admin's order. Modules are made from the order lines, one for each product or
  subscription that is not paired to another line, so the first such line of a type places it. A module made only from
  service lines comes after those, then one that is no longer in the order, then a whole-project checklist.
*/
function rankOf(type, lines) {
  if (!type) return lines.length + 2;
  const own = lines.findIndex((l) => l.module === type && l.kind !== 'service' && !l.pairing);
  if (own >= 0) return own;
  return lines.some((l) => l.module === type) ? lines.length : lines.length + 1;
}

/* In the address in place of a checklist id: the checklist that holds the next step to do (the Continue button) */
export const NEXT = 'next';

/*
  The engineer's checklists: published ones only, a card for each, and one of them open at a time at its own address
  (`checklist/:checklistId`). The server decides what is allowed; the
  screen only leaves out what cannot work, including every write control on a handed-over (view only) project.
*/
export default function ChecklistTab({ projectId, lines = [], viewOnly = false }) {
  const { checklistId } = useParams();
  const { actor } = useActor();
  const api = useApi();
  const [write, state] = useWrite();
  const [adding, setAdding] = useState(null); // the checklist a step is being added to
  const { data, error, loading, reload } = useApiQuery(
    async (api) => {
      const [checklists, checklist] = await Promise.all([api.listChecklists(projectId), api.getChecklist(projectId)]);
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
  // named in the order they were made, so "Server 1" stays Server 1, then put in the Admin's order
  const made = blocksOf(data.checklists, data.steps, data.paths);
  const blocks = [...made].sort((a, b) => rankOf(a.checklist.moduleType, lines) - rankOf(b.checklist.moduleType, lines));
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
