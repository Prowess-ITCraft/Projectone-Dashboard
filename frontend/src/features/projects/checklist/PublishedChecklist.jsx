import { useState } from 'react';
import { useActor } from '@/app/actor';
import { EmptyState } from '@/components';
import { useApi } from '@/data/api';
import { can } from '@/domain/permissions';
import { ReasonDialog } from '../ReasonDialog';
import { ConfirmDialog } from './ConfirmDialog';
import { CHECKLIST_PHASES, progressOf } from './constants';
import { PathBanner } from './PathBanner';
import { PublishedStep } from './PublishedStep';
import { reviewText } from './review';
import { StepDialog } from './StepDialog';

const MAX_REASON = 1000; // as on the server
const REASONS = {
  reject: {
    title: 'Send this step back?',
    text: (s) => `"${s.title}" goes back to the engineer, who sees your reason. The old evidence is kept in the history.`,
    label: 'Send back',
  },
  undo: {
    title: 'Undo this approval?',
    text: (s) => `"${s.title}" goes back to waiting for review.`,
    label: 'Undo approval',
  },
};

/*
  A published checklist: the engineer's progress and the review apart from it, and per step its evidence and comments.
  The Admin approves finished steps or sends them back, and can still add steps, edit their text and reset a step that
  was started. `why` is set when the project is not in progress.
*/
export function PublishedChecklist({ projectId, name, checklist, steps, path, hidden, why, write, state, lookup }) {
  const api = useApi();
  const { actor } = useActor();
  const [editing, setEditing] = useState(null); // 'new' or a step
  const [resetting, setResetting] = useState(null);
  const [deciding, setDeciding] = useState(null); // { kind: 'reject' | 'undo', step }, the step as it was on screen
  const [approving, setApproving] = useState(null); // the waiting steps the Admin is asked to confirm
  const off = Boolean(why) || state.busy;
  const title = why ?? undefined;
  const mayReview = can(actor, 'review_checklist');
  const { total, done, inProgress, pending, pct } = progressOf(steps);
  const waiting = steps.filter((s) => s.reviewStatus === 'waiting');

  const open = (setter, value) => {
    state.clear();
    setter(value);
  };
  const save = async ({ phase, ...text }) => {
    const result = await write(() =>
      editing === 'new' ? api.addChecklistStep(projectId, checklist.id, { phase, ...text }) : api.updateStep(projectId, editing.id, text),
    );
    if (result !== 'failed') setEditing(null);
  };
  const reset = async () => {
    await write(() => api.resetStep(projectId, resetting.id));
    setResetting(null);
  };
  const decide = async (reason) => {
    const { kind, step } = deciding;
    const result = await write(() => (kind === 'reject' ? api.rejectStep : api.undoApproval)(projectId, step.id, step.attempt, reason));
    if (result !== 'failed') setDeciding(null);
  };
  const approveAll = async () => {
    await write(() => api.approveAll(projectId, checklist.id, approving));
    setApproving(null);
  };

  return (
    <div className="stack">
      <PathBanner path={path} hidden={hidden} />
      <div className="ck-top">
        <div>
          <p className="note num">{`${done} of ${total} steps done, ${inProgress} in progress, ${pending} pending (${pct}%)`}</p>
          <p className="note num">{reviewText(steps)}</p>
        </div>
        {mayReview && waiting.length > 0 && (
          <button type="button" className="btn sm" disabled={off} title={title} onClick={() => open(setApproving, waiting)}>
            Approve all ({waiting.length})
          </button>
        )}
      </div>
      {CHECKLIST_PHASES.map(([phase, label]) => {
        const rows = steps.filter((s) => s.phase === phase);
        return (
          <section key={phase} aria-label={`${label} steps for ${name}`}>
            <h3 className="ck-phase">{label}</h3>
            {rows.length ? (
              <ol className="ck-list">
                {rows.map((step) => (
                  <PublishedStep
                    key={step.id}
                    projectId={projectId}
                    step={step}
                    number={steps.indexOf(step) + 1} // through the whole checklist, as the engineer sees it
                    off={off}
                    title={title}
                    mayReview={mayReview}
                    lookup={lookup}
                    onEdit={() => open(setEditing, step)}
                    onReset={() => open(setResetting, step)}
                    onApprove={() => write(() => api.approveStep(projectId, step.id, step.attempt))}
                    onReject={() => open(setDeciding, { kind: 'reject', step })}
                    onUndo={() => open(setDeciding, { kind: 'undo', step })}
                  />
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
      </div>

      {editing && (
        <StepDialog
          step={editing === 'new' ? null : editing}
          busy={state.busy}
          error={state.error}
          onSave={save}
          onClose={() => setEditing(null)}
        />
      )}
      <ConfirmDialog
        open={Boolean(resetting)}
        title="Reset this step?"
        description={
          resetting
            ? `"${resetting.title}" goes back to pending and its new evidence is deleted. Comments are kept. The engineer has to do it again.`
            : undefined
        }
        confirmLabel="Reset step"
        busy={state.busy}
        onConfirm={reset}
        onClose={() => setResetting(null)}
      />
      <ConfirmDialog
        open={Boolean(approving)}
        title={`Approve ${approving?.length === 1 ? '1 step' : `${approving?.length} steps`}?`}
        description={`Every step waiting for review in "${name}" is approved. Check the evidence first.`}
        confirmLabel="Approve all"
        busy={state.busy}
        onConfirm={approveAll}
        onClose={() => setApproving(null)}
      />
      {deciding && (
        <ReasonDialog
          open
          title={REASONS[deciding.kind].title}
          description={REASONS[deciding.kind].text(deciding.step)}
          confirmLabel={REASONS[deciding.kind].label}
          maxLength={MAX_REASON}
          busy={state.busy}
          error={state.error}
          onConfirm={decide}
          onClose={() => setDeciding(null)}
        />
      )}
    </div>
  );
}
