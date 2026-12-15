import { useState } from 'react';
import { EmptyState, StatusBadge } from '@/components';
import { useApi } from '@/data/api';
import { formatTimestamp } from '../labels';
import { StepComments } from '../StepComments';
import { ConfirmDialog } from './ConfirmDialog';
import { CHECKLIST_PHASES, progressOf, STEP_STATES } from './constants';
import { EvidenceList } from './EvidenceList';
import { StepDialog } from './StepDialog';
import { LookupPanel } from '../lookup/LookupPanel';
import { PathBanner } from './PathBanner';
import { AnswerList } from './StepQuestions';
import { StepInfo } from './StepInfo';
import { isSkipped, StepValues } from './StepValues';

const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/*
  A published checklist: progress, evidence and comments per step. The Admin can still add steps, edit their text and
  reset a step the engineer has started. `why` is set when the project is not in progress.
*/
export function PublishedChecklist({ projectId, name, checklist, steps, path, hidden, why, write, state, lookup }) {
  const api = useApi();
  const [editing, setEditing] = useState(null); // 'new' or a step
  const [resetting, setResetting] = useState(null);
  const [opened, setOpened] = useState({});
  const off = Boolean(why) || state.busy;
  const title = why ?? undefined;
  const { total, done, inProgress, pending, pct } = progressOf(steps);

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

  return (
    <div className="stack">
      <PathBanner path={path} hidden={hidden} />
      <p className="note num">{`${done} of ${total} steps done, ${inProgress} in progress, ${pending} pending (${pct}%)`}</p>
      {CHECKLIST_PHASES.map(([phase, label]) => {
        const rows = steps.filter((s) => s.phase === phase);
        return (
          <section key={phase} aria-label={`${label} steps for ${name}`}>
            <h3 className="ck-phase">{label}</h3>
            {rows.length ? (
              <ol className="ck-list">
                {rows.map((step, i) => {
                  const status = isSkipped(step) ? { label: 'Skipped', tone: 'muted' } : STEP_STATES[step.state];
                  const shown = Boolean(opened[step.id]);
                  return (
                    <li key={step.id} className="ck-step" data-state={step.state}>
                      <span className="ck-num num">{i + 1}</span>
                      <StepInfo step={step}>
                        <StatusBadge tone={status.tone} className="inline">
                          {status.label}
                        </StatusBadge>
                      </StepInfo>
                      <div className="ck-actions">
                        <button
                          type="button"
                          className="btn ghost sm"
                          aria-expanded={shown}
                          aria-label={`${shown ? 'Hide' : 'Show'} evidence and comments for ${step.title}`}
                          onClick={() => setOpened((o) => ({ ...o, [step.id]: !shown }))}
                        >
                          {count(step.evidence.length, 'file')}, {count(step.comments.length, 'comment')}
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
                        {step.state !== 'pending' && (
                          <button
                            type="button"
                            className="btn ghost sm"
                            disabled={off}
                            title={title}
                            aria-label={`Reset ${step.title}`}
                            onClick={() => open(setResetting, step)}
                          >
                            Reset
                          </button>
                        )}
                      </div>
                      <p className="ck-progress">
                        {step.progress}% done
                        {step.state === 'complete' && step.completedByName
                          ? `. Completed by ${step.completedByName}, ${formatTimestamp(step.completedAt)}`
                          : ''}
                      </p>
                      <StepValues step={step} />
                      <AnswerList step={step} />
                      {step.lookup && <LookupPanel step={step} source={lookup} />}
                      {shown && (
                        <div className="ck-detail step-panels">
                          <EvidenceList projectId={projectId} step={step} canDownload />
                          <StepComments projectId={projectId} step={step} canAct={false} />
                        </div>
                      )}
                    </li>
                  );
                })}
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
            ? `"${resetting.title}" goes back to pending and its evidence is deleted. Comments are kept. The engineer has to do it again.`
            : undefined
        }
        confirmLabel="Reset step"
        busy={state.busy}
        onConfirm={reset}
        onClose={() => setResetting(null)}
      />
    </div>
  );
}
