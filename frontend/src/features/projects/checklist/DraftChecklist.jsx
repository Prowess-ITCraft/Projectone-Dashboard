import { useState } from 'react';
import { EmptyState } from '@/components';
import { useApi } from '@/data/api';
import { ConfirmDialog } from './ConfirmDialog';
import { CHECKLIST_PHASES } from './constants';
import { StepDialog } from './StepDialog';
import { LookupPanel } from '../lookup/LookupPanel';
import { StepInfo } from './StepInfo';

/* The ids of every step, in order, after moving `id` to where `targetId` is; null when that is not a move. Dragging and
   the buttons stay inside a phase. */
function movedOrder(steps, id, targetId) {
  const ids = steps.map((s) => s.id);
  const from = ids.indexOf(id);
  const to = ids.indexOf(targetId);
  if (from < 0 || to < 0 || from === to || steps[from].phase !== steps[to].phase) return null;
  ids.splice(from, 1);
  ids.splice(to, 0, id);
  return ids;
}

/*
  A draft checklist: the Admin adds, edits, deletes and reorders steps (by dragging, or with the Move up and Move down
  buttons), then publishes or discards it. `why` is set when the project is not in progress.
*/
export function DraftChecklist({ projectId, name, checklist, steps, why, write, state, lookup }) {
  const api = useApi();
  const [editing, setEditing] = useState(null); // 'new' or a step
  const [confirm, setConfirm] = useState(null); // { kind: 'publish' | 'discard' | 'delete', step }
  const [dragged, setDragged] = useState(null);
  const off = Boolean(why) || state.busy;
  const title = why ?? undefined;

  const open = (setter, value) => {
    state.clear();
    setter(value);
  };
  const move = (id, targetId) => {
    const order = movedOrder(steps, id, targetId);
    if (order && !off) write(() => api.reorderSteps(projectId, checklist.id, order));
  };
  const save = async ({ phase, ...text }) => {
    const result = await write(() =>
      editing === 'new'
        ? api.addChecklistStep(projectId, checklist.id, { phase, ...text })
        : api.updateStep(projectId, editing.id, phase === editing.phase ? text : { ...text, phase }),
    );
    if (result !== 'failed') setEditing(null);
  };
  const answer = async () => {
    const { kind, step } = confirm;
    await write(() => {
      if (kind === 'publish') return api.publishChecklist(projectId, checklist.id);
      if (kind === 'discard') return api.discardChecklist(projectId, checklist.id);
      return api.deleteStep(projectId, step.id);
    });
    setConfirm(null);
  };

  const questions = {
    publish: {
      title: `Publish the checklist for ${name}?`,
      description: 'Assigned engineers will see it and be alerted. A published checklist cannot go back to draft or be discarded.',
      confirmLabel: 'Publish',
    },
    discard: {
      title: `Discard the draft for ${name}?`,
      description:
        'The draft and all its steps are deleted. Steps you added or edited by hand in this draft will be lost. You can generate a new one afterwards.',
      confirmLabel: 'Discard draft',
    },
    delete: {
      title: 'Delete this step?',
      description: confirm?.step ? `"${confirm.step.title}" will be removed from the draft.` : undefined,
      confirmLabel: 'Delete step',
    },
  };

  return (
    <div className="stack">
      {checklist.options?.hyper_v !== undefined && (
        <p className="ck-choice">
          {checklist.options.hyper_v ? 'Hyper-V: included' : 'Hyper-V: not included (chosen by Admin when generated)'}
        </p>
      )}
      {Object.entries(checklist.optionLabels ?? {}).map(([key, label]) => (
        <p className="ck-choice" key={key}>
          {`${label.replace(/ needed\?$/, '')}: ${checklist.options[key] ? 'included' : 'not included (chosen by Admin when generated)'}`}
        </p>
      ))}
      {CHECKLIST_PHASES.map(([phase, label]) => {
        const rows = steps.filter((s) => s.phase === phase);
        return (
          <section key={phase} aria-label={`${label} steps for ${name}`}>
            <h3 className="ck-phase">{label}</h3>
            {rows.length ? (
              <ol className="ck-list">
                {rows.map((step, i) => (
                  <li
                    key={step.id}
                    className={`ck-step${dragged === step.id ? ' dragging' : ''}`}
                    draggable={!off}
                    onDragStart={(e) => {
                      e.dataTransfer?.setData('text/plain', step.id);
                      setDragged(step.id);
                    }}
                    onDragEnd={() => setDragged(null)}
                    onDragOver={(e) => dragged && e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      if (dragged) move(dragged, step.id);
                      setDragged(null);
                    }}
                  >
                    <span className="ck-num num">{steps.indexOf(step) + 1}</span>
                    <StepInfo step={step} />
                    <div className="ck-actions">
                      <button
                        type="button"
                        className="btn ghost sm"
                        disabled={off || i === 0}
                        title={title}
                        aria-label={`Move up ${step.title}`}
                        onClick={() => move(step.id, rows[i - 1].id)}
                      >
                        Move up
                      </button>
                      <button
                        type="button"
                        className="btn ghost sm"
                        disabled={off || i === rows.length - 1}
                        title={title}
                        aria-label={`Move down ${step.title}`}
                        onClick={() => move(step.id, rows[i + 1].id)}
                      >
                        Move down
                      </button>
                      <button
                        type="button"
                        className="btn ghost sm"
                        disabled={off}
                        title={title}
                        aria-label={`Edit ${step.title}`}
                        onClick={() => open(setEditing, step)}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        className="btn ghost sm"
                        disabled={off}
                        title={title}
                        aria-label={`Delete ${step.title}`}
                        onClick={() => open(setConfirm, { kind: 'delete', step })}
                      >
                        Delete
                      </button>
                    </div>
                    {step.lookup && <LookupPanel step={step} source={lookup} />}
                  </li>
                ))}
              </ol>
            ) : (
              <EmptyState>No {label.toLowerCase()} steps.</EmptyState>
            )}
          </section>
        );
      })}

      <div className="action-row">
        <button type="button" className="btn ghost sm" disabled={off} title={title} onClick={() => open(setEditing, 'new')}>
          Add a step
        </button>
        <button
          type="button"
          className="btn sm"
          disabled={off || !steps.length}
          title={title ?? (steps.length ? undefined : 'Add at least one step before publishing.')}
          onClick={() => open(setConfirm, { kind: 'publish' })}
        >
          Publish
        </button>
        <button type="button" className="btn ghost sm" disabled={off} title={title} onClick={() => open(setConfirm, { kind: 'discard' })}>
          Discard draft
        </button>
      </div>

      {editing && (
        <StepDialog
          step={editing === 'new' ? null : editing}
          canMove
          busy={state.busy}
          error={state.error}
          onSave={save}
          onClose={() => setEditing(null)}
        />
      )}
      {confirm && <ConfirmDialog open {...questions[confirm.kind]} busy={state.busy} onConfirm={answer} onClose={() => setConfirm(null)} />}
    </div>
  );
}
