import { useState } from 'react';
import { CheckCircleIcon, LockIcon } from '@phosphor-icons/react';
import { StatusBadge } from '@/components';
import { formatTimestamp } from '../labels';
import { LookupPanel } from '../lookup/LookupPanel';
import { StepComments } from '../StepComments';
import { STEP_STATES } from './constants';
import { EvidenceList } from './EvidenceList';
import { EvidenceUpload } from './EvidenceUpload';
import { StepInfo } from './StepInfo';

const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/*
  One step as an engineer sees it. The current step is highlighted and open; a later one is locked with the reason.
  Write controls appear only for what the engineer may do now (`may`); `own` carries the move and delete controls of a
  step he added himself.
*/
export function EngineerStep({ projectId, step, number, current, lockedText, limits, may, own, busy, actions, drag, lookup }) {
  const [opened, setOpened] = useState(null);
  const complete = step.state === 'complete';
  const awaiting = step.state === 'awaiting_evidence';
  const locked = !complete && step.locked;
  const active = !complete && !locked;
  const status = STEP_STATES[step.state];
  const shown = opened ?? current;
  const hasDetail = !locked || step.evidence.length > 0 || step.comments.length > 0;
  const needsEvidence = step.evidenceRequired !== false && step.evidence.length === 0;
  const button = (label, onClick, disabled = false) => (
    <button type="button" className="btn ghost sm" disabled={busy || disabled} aria-label={`${label} ${step.title}`} onClick={onClick}>
      {label}
    </button>
  );

  return (
    <li
      className={`ck-step${current ? ' current' : ''}${locked ? ' locked' : ''}${drag?.dragging ? ' dragging' : ''}`}
      data-state={step.state}
      aria-current={current ? 'step' : undefined}
      {...drag?.props}
    >
      <span className="ck-num num">{number}</span>
      <StepInfo step={step}>
        <StatusBadge tone={status.tone} className="inline">
          {status.label}
        </StatusBadge>
        {current && (
          <StatusBadge tone="warning" className="inline">
            Current step
          </StatusBadge>
        )}
      </StepInfo>
      <div className="ck-actions">
        {own && (
          <>
            {button('Move up', own.up, !own.up)}
            {button('Move down', own.down, !own.down)}
            {own.remove && button('Delete', own.remove)}
          </>
        )}
        {hasDetail && (
          <button
            type="button"
            className="btn ghost sm"
            aria-expanded={shown}
            aria-label={`${shown ? 'Hide' : 'Show'} evidence and comments for ${step.title}`}
            onClick={() => setOpened(!shown)}
          >
            {count(step.evidence.length, 'file')}, {count(step.comments.length, 'comment')}
          </button>
        )}
      </div>

      {complete && (
        <p className="ck-progress">
          <CheckCircleIcon className="step-check" weight="fill" size={16} aria-hidden="true" />{' '}
          {step.completedByName ? `Completed by ${step.completedByName}, ${formatTimestamp(step.completedAt)}` : 'Completed'}
        </p>
      )}
      {locked && (
        <p className="ck-progress">
          <LockIcon size={15} aria-hidden="true" /> {lockedText}
        </p>
      )}

      {step.lookup && <LookupPanel step={step} source={lookup} />}

      {shown && hasDetail && (
        <div className="ck-detail step-panels">
          <div>
            <EvidenceList
              projectId={projectId}
              step={step}
              busy={busy}
              onRemove={may.upload && awaiting && !locked ? actions.removeEvidence : undefined}
            />
            {may.upload && active && <EvidenceUpload step={step} limits={limits} busy={busy} onAdd={actions.addEvidence} />}
          </div>
          <StepComments projectId={projectId} step={step} canAct={may.comment && !locked} onAdd={actions.addComment} />
        </div>
      )}

      {may.complete && active && (
        <div className="ck-detail action-row">
          <button type="button" className="btn sm" disabled={busy || needsEvidence} onClick={actions.complete}>
            Complete
          </button>
          {awaiting && (
            <button type="button" className="btn ghost sm" disabled={busy} onClick={actions.undo}>
              Set back to not started
            </button>
          )}
          {needsEvidence && <small>Add at least one evidence file to complete this step.</small>}
        </div>
      )}
    </li>
  );
}
