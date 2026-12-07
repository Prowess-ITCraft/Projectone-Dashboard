import { useState } from 'react';
import { Notice } from '@/components';
import { useActor } from '@/app/actor';
import { useApi } from '@/data/api';
import { can } from '@/domain/permissions';
import { useAction } from '@/lib/useAction';
import { ReasonDialog } from './ReasonDialog';

/*
  The buttons that move a project through intake and classification, with the reason a button is unavailable.
  Used on the overview and under the order lines so the next step is always at hand.

  Every button sits in ONE row: the step to take now in the primary style, the others secondary, all the same height.
  `extra` adds buttons at the end of that row (the order lines add "Run the rules again") and `extraNote` their note.
  The notes and any error go BELOW the row, so the buttons never move when a note changes or an error appears.
*/
export function StageActions({ snapshot, extra = null, extraNote = null }) {
  const api = useApi();
  const { actor } = useActor();
  const [run, { busy, error, clear }] = useAction();
  const [reopen, setReopen] = useState(null);
  const { project, tracker } = snapshot;
  const stage = (id) => tracker.find((s) => s.id === id);
  const intake = stage('intake');
  const classify = stage('classify');

  const confirmIntake = () => run(() => api.confirmIntake(project.id, { actor }));
  const confirmClassify = () => run(() => api.confirmClassification(project.id, { actor }));
  const doReopen = async (reason) => {
    const target = reopen;
    const ok = await run(async () => {
      await (target === 'classify'
        ? api.reopenClassification(project.id, { actor, reason })
        : api.reopenIntake(project.id, { actor, reason }));
      return true;
    });
    if (ok) setReopen(null);
  };
  const askReopen = (target) => {
    clear();
    setReopen(target);
  };

  const notes = [];
  if (intake.state !== 'done') {
    notes.push(
      !can(actor, 'confirm_intake')
        ? 'Only an Admin can confirm the lines.'
        : intake.state !== 'todo'
          ? intake.reason
          : 'You are confirming that the lines match the order.',
    );
  }
  if (intake.state === 'done' && classify.state !== 'done') {
    notes.push(
      classify.state !== 'todo'
        ? classify.reason
        : 'One module is created for each product or subscription that is not paired with another line.',
    );
  }
  if (intake.state === 'done' && !can(actor, 'reopen')) notes.push('Only an Admin can reopen a confirmed review.');
  if (extraNote) notes.push(extraNote);

  return (
    <div className="stage-actions">
      <div className="action-row next-actions">
        {intake.state !== 'done' && (
          <button
            type="button"
            className="btn"
            onClick={confirmIntake}
            disabled={busy || intake.state !== 'todo' || !can(actor, 'confirm_intake')}
          >
            Confirm intake lines
          </button>
        )}
        {intake.state === 'done' && classify.state !== 'done' && (
          <button
            type="button"
            className="btn"
            onClick={confirmClassify}
            disabled={busy || classify.state !== 'todo' || !can(actor, 'confirm_classification')}
          >
            Confirm classification and create modules
          </button>
        )}
        {intake.state === 'done' &&
          (classify.state === 'done' ? (
            <button type="button" className="btn ghost" disabled={!can(actor, 'reopen')} onClick={() => askReopen('classify')}>
              Reopen classification
            </button>
          ) : (
            <button type="button" className="btn ghost" disabled={!can(actor, 'reopen')} onClick={() => askReopen('intake')}>
              Reopen intake review
            </button>
          ))}
        {extra}
      </div>
      {notes.length > 0 && (
        <ul className="next-notes">
          {notes.map((n) => (
            <li key={n}>
              <small>{n}</small>
            </li>
          ))}
        </ul>
      )}
      {error && <Notice tone="error">{error}</Notice>}

      <ReasonDialog
        open={Boolean(reopen)}
        title={reopen === 'classify' ? 'Reopen classification' : 'Reopen intake review'}
        description={
          reopen === 'classify'
            ? 'The modules created from this classification are removed. The reason is recorded.'
            : 'The lines become editable again, and the classification and its modules are removed. The reason is recorded.'
        }
        confirmLabel="Reopen"
        busy={busy}
        error={error}
        onConfirm={doReopen}
        onClose={() => setReopen(null)}
      />
    </div>
  );
}
